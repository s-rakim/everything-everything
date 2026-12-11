//! The bar must never pull keyboard focus away from the document you're dictating
//! into. It's created non-focusable, and on Windows we also remember the last window
//! that wasn't ours and hand focus straight back to it if a click ever lands it on us.

#[cfg(windows)]
mod imp {
    use std::sync::atomic::{AtomicIsize, Ordering};
    use std::time::Duration;
    use windows_sys::Win32::Foundation::HWND;
    use windows_sys::Win32::UI::WindowsAndMessaging::{
        GetForegroundWindow, GetWindowThreadProcessId, IsWindow, SetForegroundWindow,
    };

    static LAST_OTHER: AtomicIsize = AtomicIsize::new(0);

    fn ours(hwnd: HWND) -> bool {
        let mut pid = 0u32;
        unsafe { GetWindowThreadProcessId(hwnd, &mut pid) };
        pid == std::process::id()
    }

    pub fn start_tracking() {
        std::thread::spawn(|| loop {
            let hwnd = unsafe { GetForegroundWindow() };
            if !hwnd.is_null() && !ours(hwnd) {
                LAST_OTHER.store(hwnd as isize, Ordering::Relaxed);
            }
            std::thread::sleep(Duration::from_millis(120));
        });
    }

    /// If one of our windows is in front, give focus back to where you were typing.
    pub fn give_back() -> bool {
        let now = unsafe { GetForegroundWindow() };
        if now.is_null() || !ours(now) {
            return false;
        }
        let other = LAST_OTHER.load(Ordering::Relaxed) as HWND;
        if other.is_null() || unsafe { IsWindow(other) } == 0 {
            return false;
        }
        unsafe { SetForegroundWindow(other) != 0 }
    }
}

#[cfg(not(windows))]
mod imp {
    pub fn start_tracking() {}
    pub fn give_back() -> bool {
        false
    }
}

pub use imp::{give_back, start_tracking};
