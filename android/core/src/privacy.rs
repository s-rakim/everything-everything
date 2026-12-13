//! Places VoiceType never goes: banks and money apps, password managers and authenticators,
//! and any screen with a password, PIN, card number or one-time code on it.
//!
//! The app asks here before it types, reads a screen, taps anything, learns from what you do
//! or hands a screen to the model. A yes from any check is final: there's no setting that
//! turns it off. You can add apps to the list (Prefs.privateApps), never take these off it.

use serde_json::{json, Value};

/// Why an app or screen is off limits.
pub const MONEY: &str = "money";
pub const PASSWORDS: &str = "passwords";
pub const SECRET: &str = "secret";

/// Pieces of a package name or app name that only show up in money or password apps.
const PIECES: &[(&str, &str)] = &[
    // banks, mobile money, payments, loans, investing
    ("bank", MONEY), ("mpesa", MONEY), ("pesa", MONEY), ("paisa", MONEY), ("money", MONEY),
    ("wallet", MONEY), ("financ", MONEY), ("loan", MONEY), ("credit", MONEY), ("invest", MONEY),
    ("trading", MONEY), ("crypto", MONEY), ("bitcoin", MONEY), ("paypal", MONEY), ("venmo", MONEY),
    ("revolut", MONEY), ("binance", MONEY), ("coinbase", MONEY), ("metamask", MONEY), ("mshwari", MONEY),
    ("fuliza", MONEY), ("timiza", MONEY), ("mkopa", MONEY), ("okash", MONEY), ("zelle", MONEY),
    ("transferwise", MONEY), ("monzo", MONEY), ("paytm", MONEY), ("phonepe", MONEY), ("palmpay", MONEY),
    ("moniepoint", MONEY), ("flutterwave", MONEY), ("mysafaricom", MONEY), ("citimobile", MONEY),
    ("wellsfargo", MONEY), ("capitalone", MONEY), ("americanexpress", MONEY), ("hsbc", MONEY),
    ("barclays", MONEY), ("stanbic", MONEY), ("ncba", MONEY), ("capitec", MONEY), ("sendwave", MONEY),
    ("remitly", MONEY), ("worldremit", MONEY), ("westernunion", MONEY), ("skrill", MONEY),
    ("payoneer", MONEY), ("robinhood", MONEY), ("etoro", MONEY), ("webull", MONEY), ("schwab", MONEY),
    ("kucoin", MONEY), ("bybit", MONEY), ("bitget", MONEY), ("squareup", MONEY),
    // passwords and sign-in codes
    ("password", PASSWORDS), ("passwd", PASSWORDS), ("authenticator", PASSWORDS), ("bitwarden", PASSWORDS),
    ("lastpass", PASSWORDS), ("1password", PASSWORDS), ("onepassword", PASSWORDS), ("dashlane", PASSWORDS),
    ("keepass", PASSWORDS), ("enpass", PASSWORDS), ("nordpass", PASSWORDS), ("roboform", PASSWORDS),
    ("authy", PASSWORDS), ("samsungpass", PASSWORDS), ("keychain", PASSWORDS), ("safeincloud", PASSWORDS),
    ("freeotp", PASSWORDS), ("twofas", PASSWORDS), ("vault", PASSWORDS), ("credentialmanager", PASSWORDS),
];

/// Whole words that do the same, but would catch innocent apps if matched inside other words
/// ("pay" in "display", "pass" in "compass").
const WORDS: &[(&str, &str)] = &[
    ("pay", MONEY), ("gpay", MONEY), ("spay", MONEY), ("cash", MONEY), ("wise", MONEY), ("chase", MONEY),
    ("citi", MONEY), ("amex", MONEY), ("absa", MONEY), ("kcb", MONEY), ("dtb", MONEY), ("fnb", MONEY),
    ("equity", MONEY), ("tala", MONEY), ("chime", MONEY), ("kuda", MONEY), ("opay", MONEY), ("momo", MONEY),
    ("chipper", MONEY), ("kraken", MONEY), ("sacco", MONEY), ("forex", MONEY), ("stocks", MONEY),
    ("broker", MONEY), ("trade", MONEY), ("ledger", MONEY), ("trezor", MONEY), ("exodus", MONEY),
    ("okx", MONEY), ("n26", MONEY), ("fidelity", MONEY), ("vanguard", MONEY), ("btc", MONEY),
    // the SIM menu is where M-PESA and other mobile money live on many phones
    ("stk", MONEY), ("toolkit", MONEY),
    ("pass", PASSWORDS), ("keeper", PASSWORDS), ("aegis", PASSWORDS), ("otp", PASSWORDS),
    ("2fa", PASSWORDS), ("mfa", PASSWORDS),
];

/// Apps that hold sign-ins and saved passwords under plain names. (USSD menus, *334# and the
/// like, show in the phone app; Privacy.kt keeps out of those when one is waiting for a reply.)
const APPS: &[(&str, &str)] = &[
    ("com.google.android.gms", PASSWORDS),
    ("com.android.credentialmanager", PASSWORDS),
    ("com.google.android.gms.ui", PASSWORDS),
];

/// Words on a screen that mean a secret is being typed or shown.
const SECRET_PHRASES: &[&str] = &[
    "password", "passcode", "passkey", "enter pin", "enter your pin", "enter m pesa pin", "enter mpesa pin",
    "m pesa pin", "mpesa pin", "pin code", "pin number", "your pin", "new pin", "confirm pin", "atm pin",
    "one time password", "one time code", "one time pin", "verification code", "security code",
    "authentication code", "login code", "sign in code", "otp", "cvv", "cvc", "cvv2", "card number",
    "card details", "expiry date", "account number", "iban", "routing number", "sort code", "swift code",
    "seed phrase", "recovery phrase", "secret recovery phrase", "private key", "mnemonic", "social security",
    // money messages: M-PESA and bank SMS, balances
    "m pesa balance", "mpesa balance", "transaction cost", "avail bal", "available balance",
    "account balance", "new balance", "your balance", "has been debited", "has been credited",
    "fuliza m pesa", "amount due", "loan limit",
];

/// Ids that mark a box for a secret even when it's not flagged as a password box.
const SECRET_IDS: &[&str] = &["password", "passwd", "passcode", "pin", "otp", "cvv", "cvc", "card_number", "cardnumber", "security_code", "verification_code", "account_number"];

/// Lowercase words, splitting camelCase too: "MySafaricom" -> "my safaricom", "PayPal" -> "pay pal".
fn words(s: &str) -> Vec<String> {
    let mut out = Vec::new();
    let mut cur = String::new();
    let mut prev_lower = false;
    for c in s.chars() {
        if c.is_alphanumeric() {
            if c.is_uppercase() && prev_lower && !cur.is_empty() {
                out.push(std::mem::take(&mut cur));
            }
            prev_lower = c.is_lowercase() || c.is_ascii_digit();
            cur.extend(c.to_lowercase());
        } else {
            prev_lower = false;
            if !cur.is_empty() {
                out.push(std::mem::take(&mut cur));
            }
        }
    }
    if !cur.is_empty() {
        out.push(cur);
    }
    out
}

/// Letters and digits only, lowercase: "M-PESA" -> "mpesa".
fn squash(s: &str) -> String {
    s.chars().filter(|c| c.is_alphanumeric()).flat_map(char::to_lowercase).collect()
}

fn named(text: &str) -> Option<&'static str> {
    if text.trim().is_empty() {
        return None;
    }
    // pieces are looked for in each part of the name, so "com.equitybank.app" finds "bank"
    // but words that only meet across a dot ("com.example.passport") don't make a match
    let parts = text.split(|c: char| !c.is_alphanumeric()).map(|p| p.to_lowercase()).collect::<Vec<_>>();
    let squashed = squash(text);
    for (piece, why) in PIECES {
        if parts.iter().any(|p| p.contains(piece)) || (piece.len() >= 5 && squashed.contains(piece)) {
            return Some(why);
        }
    }
    let ws = words(text);
    for (w, why) in WORDS {
        if ws.iter().any(|x| x == w) {
            return Some(why);
        }
    }
    let joined = format!(" {} ", ws.join(" "));
    if joined.contains(" sim toolkit ") || joined.contains(" sim menu ") {
        return Some(MONEY);
    }
    None
}

/// Is this app off limits? `label` is the name under its icon.
pub fn app(pkg: &str, label: &str) -> Option<&'static str> {
    let pkg = pkg.trim();
    for (p, why) in APPS {
        if pkg == *p || pkg.starts_with(&format!("{p}.")) {
            return Some(why);
        }
    }
    named(pkg).or_else(|| named(label))
}

fn plain(s: &str) -> String {
    format!(" {} ", words(s).join(" "))
}

fn secret_text(text: &str) -> bool {
    let t = plain(text);
    SECRET_PHRASES.iter().any(|p| t.contains(&format!(" {p} ")))
}

fn secret_box(node: &Value) -> bool {
    if node["p"].as_bool() == Some(true) {
        return true;
    }
    let id = node["i"].as_str().unwrap_or("").to_lowercase();
    let id = id.rsplit('/').next().unwrap_or("");
    let id_words: Vec<&str> = id.split('_').collect();
    if SECRET_IDS.iter().any(|s| id == *s || id.contains(&format!("{s}_")) || id.ends_with(&format!("_{s}")) || id_words.contains(s)) {
        return true;
    }
    secret_text(node["h"].as_str().unwrap_or("")) || secret_text(node["t"].as_str().unwrap_or(""))
}

/// A browser's address bar showing a bank or a password site.
fn site(node: &Value) -> Option<&'static str> {
    let id = node["i"].as_str().unwrap_or("").to_lowercase();
    if !(id.contains("url") || id.contains("location_bar") || id.contains("address") || id.contains("omnibox")) {
        return None;
    }
    let text = node["t"].as_str().unwrap_or("").trim().to_lowercase();
    let host = text.trim_start_matches("https://").trim_start_matches("http://").split(['/', '?', '#', ' ']).next().unwrap_or("");
    if !host.contains('.') {
        return None;
    }
    named(host)
}

/// Is the text box with the cursor one for a secret? `node` is {t, h, i, p}.
pub fn input(node: &Value) -> Option<&'static str> {
    secret_box(node).then_some(SECRET)
}

/// Does this screen show or ask for something private? `nodes` are the visible things on it,
/// each {t: text, h: hint, i: view id, p: password box, e: editable}.
pub fn screen(nodes: &[Value]) -> Option<&'static str> {
    for n in nodes {
        let editable = n["e"].as_bool() == Some(true);
        if n["p"].as_bool() == Some(true) || (editable && secret_box(n)) {
            return Some(SECRET);
        }
        if let Some(why) = site(n) {
            return Some(why);
        }
        let t = n["t"].as_str().unwrap_or("");
        if t.len() <= 400 && secret_text(t) {
            return Some(SECRET);
        }
    }
    None
}

/// A spoken request about money or passwords ("send 500 shillings on M-PESA", "what's my
/// Gmail password"): never handed to another assistant.
pub fn phrase(text: &str) -> Option<&'static str> {
    if secret_text(text) {
        return Some(SECRET);
    }
    let t = plain(text);
    for p in [" send money ", " withdraw ", " transfer ", " lipa na ", " tuma pesa ", " buy airtime ", " pin ", " balance "] {
        if t.contains(p) {
            return Some(MONEY);
        }
    }
    named(text)
}

/// {"op": "private", "pkg"?, "label"?, "nodes"?, "input"?, "phrase"?} -> {"private": bool, "why"}.
pub fn handle(req: &Value) -> Value {
    let why = app(req["pkg"].as_str().unwrap_or(""), req["label"].as_str().unwrap_or(""))
        .or_else(|| req["phrase"].as_str().and_then(phrase))
        .or_else(|| req.get("input").filter(|v| v.is_object()).and_then(input))
        .or_else(|| req["nodes"].as_array().and_then(|n| screen(n)));
    match why {
        Some(w) => json!({"private": true, "why": w}),
        None => json!({"private": false}),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn money_and_password_apps_are_off_limits() {
        for (pkg, label) in [
            ("com.safaricom.mpesa.lifestyle", "M-PESA"),
            ("com.safaricom.mysafaricom", "My Safaricom"),
            ("ke.co.equitybank.oneequity", "Equity Mobile"),
            ("com.kcbbankgroup.kcbmobile", "KCB App"),
            ("com.ncbagroup.loop", "NCBA Loop"),
            ("com.inventureaccess.safarirafiki", "Tala"),
            ("com.google.android.apps.walletnfcrel", "Google Wallet"),
            ("com.google.android.apps.nbu.paisa.user", "Google Pay"),
            ("com.samsung.android.spay", "Samsung Wallet"),
            ("com.paypal.android.p2pmobile", "PayPal"),
            ("com.squareup.cash", "Cash App"),
            ("com.chase.sig.android", "Chase"),
            ("com.transferwise.android", "Wise"),
            ("com.binance.dev", "Binance"),
            ("com.x8bit.bitwarden", "Bitwarden"),
            ("com.lastpass.lpandroid", "LastPass"),
            ("com.agilebits.onepassword", "1Password"),
            ("com.callpod.android_apps.keeper", "Keeper"),
            ("proton.android.pass", "Proton Pass"),
            ("com.google.android.apps.authenticator2", "Authenticator"),
            ("com.azure.authenticator", "Authenticator"),
            ("com.authy.authy", "Authy"),
            ("com.beemdevelopment.aegis", "Aegis"),
            ("com.android.stk", "SIM Toolkit"),
            ("com.google.android.gms", "Google Play services"),
            ("com.android.credentialmanager", "Credential Manager"),
            ("com.example.whatever", "Equity Bank"),
            ("com.example.whatever", "MyBankApp"),
        ] {
            assert!(app(pkg, label).is_some(), "{pkg} ({label}) should be off limits");
        }
        assert_eq!(app("com.x8bit.bitwarden", "Bitwarden"), Some(PASSWORDS));
        assert_eq!(app("com.safaricom.mpesa.lifestyle", "M-PESA"), Some(MONEY));
    }

    #[test]
    fn everyday_apps_are_not() {
        for (pkg, label) in [
            ("com.whatsapp", "WhatsApp"),
            ("com.whatsapp.w4b", "WhatsApp Business"),
            ("com.instagram.android", "Instagram"),
            ("com.zhiliaoapp.musically", "TikTok"),
            ("com.google.android.youtube", "YouTube"),
            ("com.android.chrome", "Chrome"),
            ("com.google.android.gm", "Gmail"),
            ("com.google.android.apps.maps", "Maps"),
            ("com.spotify.music", "Spotify"),
            ("org.telegram.messenger", "Telegram"),
            ("org.thoughtcrime.securesms", "Signal"),
            ("com.facebook.katana", "Facebook"),
            ("com.facebook.orca", "Messenger"),
            ("com.snapchat.android", "Snapchat"),
            ("com.twitter.android", "X"),
            ("com.pinterest", "Pinterest"),
            ("com.netflix.mediaclient", "Netflix"),
            ("com.ubercab", "Uber"),
            ("ee.mtakso.client", "Bolt"),
            ("com.google.android.apps.messaging", "Messages"),
            ("com.google.android.dialer", "Phone"),
            ("com.google.android.contacts", "Contacts"),
            ("com.google.android.GoogleCamera", "Camera"),
            ("com.google.android.apps.photos", "Photos"),
            ("com.google.android.apps.nbu.files", "Files"),
            ("com.android.settings", "Settings"),
            ("com.android.vending", "Play Store"),
            ("com.google.android.keep", "Keep Notes"),
            ("us.zoom.videomeetings", "Zoom"),
            ("com.discord", "Discord"),
            ("com.duolingo", "Duolingo"),
            ("com.google.android.apps.bard", "Gemini"),
            ("com.opera.browser", "Opera"),
            ("com.sec.android.app.sbrowser", "Samsung Internet"),
            ("com.google.android.calculator", "Calculator"),
            ("com.google.android.deskclock", "Clock"),
            ("com.viber.voip", "Viber"),
            ("com.truecaller", "Truecaller"),
            ("com.linkedin.android", "LinkedIn"),
            ("com.reddit.frontpage", "Reddit"),
            ("com.instagram.barcelona", "Threads"),
            ("com.google.android.apps.youtube.music", "YouTube Music"),
            ("com.waze", "Waze"),
            ("com.shazam.android", "Shazam"),
            ("com.example.compass", "Compass"),
            ("com.example.display", "Display Tools"),
            ("com.example.passport", "Passport Photo"),
            ("io.github.srakim.voicetype", "VoiceType"),
        ] {
            assert_eq!(app(pkg, label), None, "{pkg} ({label}) should be usable");
        }
    }

    fn node(t: &str) -> Value {
        json!({"t": t})
    }

    #[test]
    fn screens_with_secrets() {
        assert_eq!(screen(&[node("Inbox"), json!({"t": "", "p": true, "e": true})]), Some(SECRET));
        assert_eq!(screen(&[json!({"t": "", "h": "Enter PIN", "e": true})]), Some(SECRET));
        assert_eq!(screen(&[json!({"t": "", "i": "com.app:id/otp_input", "e": true})]), Some(SECRET));
        assert_eq!(screen(&[node("Enter M-PESA PIN")]), Some(SECRET));
        assert_eq!(screen(&[node("Your verification code is 482913")]), Some(SECRET));
        assert_eq!(screen(&[node("Use 4821 as your OTP")]), Some(SECRET));
        assert_eq!(screen(&[node("QK1ABC Confirmed. Ksh500.00 sent to JOHN 0712345678. New M-PESA balance is Ksh2,000.00. Transaction cost, Ksh7.00.")]), Some(SECRET));
        assert_eq!(screen(&[node("Card number")]), Some(SECRET));
        assert_eq!(screen(&[node("Password Manager")]), Some(SECRET));
        // a browser on a bank's site
        assert_eq!(screen(&[json!({"t": "equitybank.co.ke/login", "i": "com.android.chrome:id/url_bar"})]), Some(MONEY));
        assert_eq!(screen(&[json!({"t": "https://www.paypal.com/signin", "i": "org.mozilla.firefox:id/mozac_browser_toolbar_url_view"})]), Some(MONEY));
        assert_eq!(screen(&[json!({"t": "vault.bitwarden.com", "i": "com.android.chrome:id/url_bar"})]), Some(PASSWORDS));
    }

    #[test]
    fn everyday_screens_are_fine() {
        assert_eq!(screen(&[node("Mom"), node("Are we still on for dinner?"), node("Message"), node("Send"), node("Voice call")]), None);
        assert_eq!(screen(&[node("Like"), node("Comment"), node("Share"), node("Pinned post"), node("Spinning class at 6")]), None);
        assert_eq!(screen(&[json!({"t": "youtube.com/watch?v=abc", "i": "com.android.chrome:id/url_bar"})]), None);
        assert_eq!(screen(&[json!({"t": "Search or type web address", "i": "com.android.chrome:id/url_bar", "e": true})]), None);
        assert_eq!(screen(&[json!({"t": "", "h": "Message", "i": "com.whatsapp:id/entry", "e": true})]), None);
        assert_eq!(screen(&[json!({"t": "", "i": "com.app:id/spinner", "e": true})]), None);
    }

    #[test]
    fn the_box_with_the_cursor() {
        assert_eq!(input(&json!({"t": "", "p": true})), Some(SECRET));
        assert_eq!(input(&json!({"t": "", "h": "One-time code"})), Some(SECRET));
        assert_eq!(input(&json!({"t": "", "i": "com.bank:id/pin"})), Some(SECRET));
        assert_eq!(input(&json!({"t": "", "h": "Message"})), None);
        // a chat that mentions a code is fine to type into; the box itself isn't for one
        assert_eq!(input(&json!({"t": "see you at 6", "h": "Type a message"})), None);
    }

    #[test]
    fn requests_never_handed_on() {
        assert!(phrase("send 500 shillings to John on M-PESA").is_some());
        assert!(phrase("tuma pesa kwa mama").is_some());
        assert!(phrase("what's my gmail password").is_some());
        assert!(phrase("open my bank app").is_some());
        assert!(phrase("check my balance").is_some());
        assert_eq!(phrase("set an alarm for 6 tomorrow"), None);
        assert_eq!(phrase("what's the weather like"), None);
        assert_eq!(phrase("turn on the flashlight"), None);
        assert_eq!(phrase("remind me to call mom at 5"), None);
    }

    #[test]
    fn one_call() {
        assert_eq!(handle(&json!({"op": "private", "pkg": "com.safaricom.mpesa.lifestyle", "label": "M-PESA"})), json!({"private": true, "why": "money"}));
        assert_eq!(handle(&json!({"op": "private", "pkg": "com.whatsapp", "label": "WhatsApp", "nodes": [{"t": "hi"}]})), json!({"private": false}));
        assert_eq!(handle(&json!({"op": "private", "pkg": "com.whatsapp", "label": "WhatsApp", "input": {"t": "", "p": true}})), json!({"private": true, "why": "secret"}));
    }
}
