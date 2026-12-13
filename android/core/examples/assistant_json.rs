//! Runs one assistant request from the command line, for trying prompts on a computer:
//!     echo '{"op":"llm_prompt","phrase":"..."}' | cargo run --example assistant_json
use std::io::Read;

fn main() {
    let mut input = String::new();
    std::io::stdin().read_to_string(&mut input).expect("stdin");
    println!("{}", voicetype_core::assistant_json(&input));
}
