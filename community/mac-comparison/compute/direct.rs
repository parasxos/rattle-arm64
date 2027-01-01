fn transform(x: &[f64], y: &mut [f64], transpose: bool) {
    for i in 0..x.len() {
        let mut sum = 0.0;
        for j in 0..x.len() {
            let k = i + j;
            let row = if transpose { j } else { i };
            let denominator = k * (k + 1) / 2 + row + 1;
            sum += x[j] / denominator as f64;
        }
        y[i] = sum;
    }
}

// Approximate the spectral norm by power iteration on A^T A.
fn spectral(n: usize, seed: u64) -> u64 {
    let mut x = units(n, seed);
    let mut y = vec![0.0; n];
    let mut z = vec![0.0; n];
    for _ in 0..10 {
        transform(&x, &mut z, false);
        transform(&z, &mut y, true);
        transform(&y, &mut z, false);
        transform(&z, &mut x, true);
    }
    let mut xy = 0.0;
    let mut yy = 0.0;
    let mut sum = 0;
    for i in 0..n {
        xy += x[i] * y[i];
        yy += y[i] * y[i];
        sum = mix(mix(sum, x[i].to_bits()), y[i].to_bits());
    }
    mix(sum, (xy / yy).sqrt().to_bits())
}
