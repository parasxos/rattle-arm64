// SPDX-License-Identifier: Apache-2.0
//! Inline, allocation-free lock for the Darwin bootstrap allocator test only.

#[cfg(not(all(test, target_os = "macos")))]
compile_error!("only for the macOS allocator test");

use std::cell::UnsafeCell;
use std::marker::PhantomData;
use std::ops::{Deref, DerefMut};
use std::sync::LockResult;
use std::sync::atomic::{AtomicUsize, Ordering};

unsafe extern "C" {
    fn os_unfair_lock_lock(lock: *mut u32);
    fn os_unfair_lock_unlock(lock: *mut u32);
}

pub struct Mutex<T> {
    word: UnsafeCell<u32>,
    takes: AtomicUsize,
    value: UnsafeCell<T>,
}

// SAFETY: only the exclusive guard exposes the value. No shared access to T escapes it.
unsafe impl<T: Send> Sync for Mutex<T> {}

// A borrowed lock stays at one address. Only its owning thread may unlock it.
pub struct MutexGuard<'a, T>(&'a Mutex<T>, PhantomData<*mut ()>);

impl<T> Mutex<T> {
    pub const fn new(value: T) -> Self {
        Self {
            word: UnsafeCell::new(0), // OS_UNFAIR_LOCK_INIT in the checked SDK
            takes: AtomicUsize::new(0),
            value: UnsafeCell::new(value),
        }
    }

    pub fn lock(&self) -> LockResult<MutexGuard<'_, T>> {
        // SAFETY: the initialized word is aligned and borrowed through unlock.
        unsafe { os_unfair_lock_lock(self.word.get()) };
        self.takes.fetch_add(1, Ordering::Relaxed);
        Ok(MutexGuard(self, PhantomData))
    }
}

impl<T> Deref for MutexGuard<'_, T> {
    type Target = T;
    fn deref(&self) -> &T {
        // SAFETY: the guard holds the lock for the lifetime of the reference.
        unsafe { &*self.0.value.get() }
    }
}

impl<T> DerefMut for MutexGuard<'_, T> {
    fn deref_mut(&mut self) -> &mut T {
        // SAFETY: this is the only guard and the borrow is exclusive.
        unsafe { &mut *self.0.value.get() }
    }
}

impl<T> Drop for MutexGuard<'_, T> {
    fn drop(&mut self) {
        // SAFETY: construction acquired this exact lock, and the guard is !Send.
        unsafe { os_unfair_lock_unlock(self.0.word.get()) };
    }
}

#[test]
fn vec_takes_the_class_lock() {
    // Above KEPT_UP_TO there is no batch left over in the local cache.
    let size = 2 * super::KEPT_UP_TO;
    let takes = &super::OPEN[super::class_of_size(size)].takes;
    let before = takes.load(Ordering::Relaxed);
    let bytes = std::hint::black_box(vec![17u8; size]);
    assert!(
        takes.load(Ordering::Relaxed) > before,
        "Vec missed the allocator class lock"
    );
    assert_eq!(bytes[size - 1], 17);
}
