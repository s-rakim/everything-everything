# The web pages call these by name.
-keepclassmembers class * {
    @android.webkit.JavascriptInterface <methods>;
}
# The Rust library looks these up by their full names.
-keep class io.github.srakim.voicetype.Core { *; }
-keepclasseswithmembernames class * {
    native <methods>;
}
