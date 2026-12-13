// The JNI bridge to llama.cpp for VoiceType's optional on-device model (Llm.kt).
//
// One model at a time, used from one thread. Each request is a short chat (instructions,
// examples, the request) and a grammar the answer must follow. The start of the chat is the
// same every time, so what the model already read is kept and only the new part is read.
// Nothing here is logged: requests and answers can hold names and messages.

#include <jni.h>
#include <android/log.h>

#include <chrono>
#include <mutex>
#include <string>
#include <vector>

#include "llama.h"

namespace {

std::mutex mu;
llama_model *model = nullptr;
llama_context *ctx = nullptr;
std::vector<llama_token> seen;  // what the model has read so far, in order
std::string chat_template;

void on_log(ggml_log_level level, const char *text, void *) {
    // errors only, and only llama.cpp's own words (file names, sizes), never the chat
    if (level == GGML_LOG_LEVEL_ERROR) __android_log_print(ANDROID_LOG_WARN, "VoiceType", "llm: %s", text);
}

std::string utf8(JNIEnv *env, jstring s) {
    if (s == nullptr) return {};
    const char *c = env->GetStringUTFChars(s, nullptr);
    std::string out(c ? c : "");
    if (c) env->ReleaseStringUTFChars(s, c);
    return out;
}

jstring jstr(JNIEnv *env, const std::string &s) {
    // the model can stop in the middle of a multi-byte character: keep only whole ones
    std::string clean;
    clean.reserve(s.size());
    for (size_t i = 0; i < s.size();) {
        unsigned char c = s[i];
        size_t n = c < 0x80 ? 1 : (c >> 5) == 6 ? 2 : (c >> 4) == 14 ? 3 : (c >> 3) == 30 ? 4 : 0;
        if (n == 0 || i + n > s.size()) break;
        // NewStringUTF wants Java's "modified UTF-8": 4-byte characters (emoji) become two 3-byte halves
        if (n == 4) {
            uint32_t cp = ((c & 0x07) << 18) | ((s[i + 1] & 0x3F) << 12) | ((s[i + 2] & 0x3F) << 6) | (s[i + 3] & 0x3F);
            cp -= 0x10000;
            for (uint32_t half : {0xD800 + (cp >> 10), 0xDC00 + (cp & 0x3FF)}) {
                clean += char(0xE0 | (half >> 12));
                clean += char(0x80 | ((half >> 6) & 0x3F));
                clean += char(0x80 | (half & 0x3F));
            }
        } else {
            clean.append(s, i, n);
        }
        i += n;
    }
    return env->NewStringUTF(clean.c_str());
}

void unload() {
    if (ctx) llama_free(ctx);
    if (model) llama_model_free(model);
    ctx = nullptr;
    model = nullptr;
    seen.clear();
}

std::vector<llama_token> tokenize(const llama_vocab *vocab, const std::string &text) {
    std::vector<llama_token> out(text.size() + 16);
    int n = llama_tokenize(vocab, text.c_str(), (int32_t) text.size(), out.data(), (int32_t) out.size(), true, true);
    if (n < 0) {
        out.resize(-n);
        n = llama_tokenize(vocab, text.c_str(), (int32_t) text.size(), out.data(), (int32_t) out.size(), true, true);
    }
    out.resize(n > 0 ? n : 0);
    return out;
}

std::string apply_template(const std::vector<std::string> &roles, const std::vector<std::string> &contents) {
    std::vector<llama_chat_message> msgs;
    for (size_t i = 0; i < roles.size(); i++) msgs.push_back({roles[i].c_str(), contents[i].c_str()});
    for (const char *tmpl : {chat_template.c_str(), "chatml"}) {
        std::vector<char> buf(16384);
        int n = llama_chat_apply_template(tmpl, msgs.data(), msgs.size(), true, buf.data(), (int32_t) buf.size());
        if (n > (int) buf.size()) {
            buf.resize(n);
            n = llama_chat_apply_template(tmpl, msgs.data(), msgs.size(), true, buf.data(), (int32_t) buf.size());
        }
        if (n > 0) return std::string(buf.data(), n);
    }
    return {};
}

}  // namespace

extern "C" JNIEXPORT jstring JNICALL
Java_io_github_srakim_voicetype_Llm_nativeLoad(JNIEnv *env, jclass, jstring path, jint threads, jint n_ctx) {
    std::lock_guard<std::mutex> lock(mu);
    unload();
    llama_log_set(on_log, nullptr);
    llama_backend_init();
    auto mp = llama_model_default_params();
    mp.n_gpu_layers = 0;
    model = llama_model_load_from_file(utf8(env, path).c_str(), mp);
    if (!model) return jstr(env, "!That file isn't a model VoiceType can use.");
    auto cp = llama_context_default_params();
    cp.n_ctx = (uint32_t) n_ctx;
    cp.n_batch = 512;
    cp.n_ubatch = 512;
    cp.n_threads = threads;
    cp.n_threads_batch = threads;
    cp.no_perf = true;
    ctx = llama_init_from_model(model, cp);
    if (!ctx) {
        unload();
        return jstr(env, "!Not enough memory for this model.");
    }
    const char *t = llama_model_chat_template(model, nullptr);
    chat_template = t ? t : "chatml";
    char desc[160] = {0};
    llama_model_desc(model, desc, sizeof desc);
    return jstr(env, desc);
}

extern "C" JNIEXPORT void JNICALL
Java_io_github_srakim_voicetype_Llm_nativeUnload(JNIEnv *, jclass) {
    std::lock_guard<std::mutex> lock(mu);
    unload();
}

/** The model's answer, or "!" and what went wrong. */
extern "C" JNIEXPORT jstring JNICALL
Java_io_github_srakim_voicetype_Llm_nativeGenerate(JNIEnv *env, jclass, jobjectArray jroles, jobjectArray jcontents,
                                                    jstring jgrammar, jint max_tokens, jint timeout_ms) {
    std::lock_guard<std::mutex> lock(mu);
    if (!model || !ctx) return jstr(env, "!No model loaded.");
    auto started = std::chrono::steady_clock::now();
    auto late = [&] {
        return std::chrono::steady_clock::now() - started > std::chrono::milliseconds(timeout_ms);
    };

    std::vector<std::string> roles, contents;
    jsize n = env->GetArrayLength(jroles);
    for (jsize i = 0; i < n; i++) {
        auto r = (jstring) env->GetObjectArrayElement(jroles, i);
        auto c = (jstring) env->GetObjectArrayElement(jcontents, i);
        roles.push_back(utf8(env, r));
        contents.push_back(utf8(env, c));
        env->DeleteLocalRef(r);
        env->DeleteLocalRef(c);
    }
    std::string prompt = apply_template(roles, contents);
    if (prompt.empty()) return jstr(env, "!Couldn't build the request.");

    const llama_vocab *vocab = llama_model_get_vocab(model);
    std::vector<llama_token> tokens = tokenize(vocab, prompt);
    if (tokens.empty()) return jstr(env, "!Couldn't read the request.");
    if (tokens.size() + max_tokens > llama_n_ctx(ctx)) return jstr(env, "!The request is too long for this model.");

    // keep what's already been read (the instructions and examples), read only the rest
    size_t keep = 0;
    while (keep < seen.size() && keep < tokens.size() && seen[keep] == tokens[keep]) keep++;
    if (keep == tokens.size()) keep--;  // the last token must be read again to get an answer from it
    llama_memory_t mem = llama_get_memory(ctx);
    if (!llama_memory_seq_rm(mem, 0, (llama_pos) keep, -1)) {
        llama_memory_clear(mem, true);
        keep = 0;
    }
    seen.resize(keep);
    for (size_t i = keep; i < tokens.size(); i += 512) {
        int32_t len = (int32_t) std::min<size_t>(512, tokens.size() - i);
        if (llama_decode(ctx, llama_batch_get_one(tokens.data() + i, len)) != 0) {
            llama_memory_clear(mem, true);
            seen.clear();
            return jstr(env, "!The model couldn't read the request.");
        }
        seen.insert(seen.end(), tokens.begin() + i, tokens.begin() + i + len);
        if (late()) return jstr(env, "!The model took too long.");
    }

    std::string grammar = utf8(env, jgrammar);
    llama_sampler *chain = llama_sampler_chain_init(llama_sampler_chain_default_params());
    if (!grammar.empty()) {
        llama_sampler *g = llama_sampler_init_grammar(vocab, grammar.c_str(), "root");
        if (!g) {
            llama_sampler_free(chain);
            return jstr(env, "!Bad grammar.");
        }
        llama_sampler_chain_add(chain, g);
    }
    llama_sampler_chain_add(chain, llama_sampler_init_greedy());

    std::string out;
    bool timed_out = false;
    for (int i = 0; i < max_tokens; i++) {
        llama_token tok = llama_sampler_sample(chain, ctx, -1);
        if (llama_vocab_is_eog(vocab, tok)) break;
        char piece[256];
        int len = llama_token_to_piece(vocab, tok, piece, sizeof piece, 0, false);
        if (len > 0) out.append(piece, len);
        if (llama_decode(ctx, llama_batch_get_one(&tok, 1)) != 0) break;
        seen.push_back(tok);
        if (late()) {
            timed_out = true;
            break;
        }
    }
    llama_sampler_free(chain);
    if (timed_out) return jstr(env, "!The model took too long.");
    return jstr(env, out);
}
