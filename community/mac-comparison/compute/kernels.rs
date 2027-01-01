// SPDX-License-Identifier: Apache-2.0
// run.py appends the shared kernels from macos/bench before compiling this file.
use std::time::Instant;

// SPECTRAL
fn matrix(n: usize, seed: u64) -> u64 {
    let a = units(n * n, seed);
    let b = units(n * n, seed ^ 1);
    let mut c = vec![0.0; n * n];
    multiply(&a, &b, &mut c, n);
    let mut sum = 0;
    for v in c {
        sum = mix(sum, v.to_bits());
    }
    sum
}

fn nbody(n: usize, seed: u64) -> u64 {
    let mut system = bodies(n, seed);
    attract(&mut system, 8);
    let mut sum = 0;
    for b in system {
        sum = mix(mix(mix(sum, b.x.to_bits()), b.y.to_bits()), b.z.to_bits());
        sum = mix(mix(mix(sum, b.vx.to_bits()), b.vy.to_bits()), b.vz.to_bits());
    }
    sum
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let seed: u64 = args[1].parse().unwrap();
    // Read sizes at run time, so that no compiler sees a constant problem.
    for i in 2..7 {
        let n: usize = args[i].parse().unwrap();
        let start = Instant::now();
        let result = match i {
            2 => lookup(n, seed),
            3 => sieve(n, seed),
            4 => matrix(n, seed),
            5 => spectral(n, seed),
            _ => nbody(n, seed),
        };
        let ns = start.elapsed().as_nanos() as u64;
        println!("{result} {ns}");
    }
}
