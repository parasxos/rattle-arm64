// The triangular denominators do not depend on the iteration. Cache them
// in row order for each of the two products. Keep each division exact.
fn denominators(n: usize, transpose: bool) -> Vec<f64> {
    let mut table = Vec::with_capacity(n * n);
    for i in 0..n {
        for j in 0..n {
            let k = i + j;
            let row = if transpose { j } else { i };
            table.push((k * (k + 1) / 2 + row + 1) as f64);
        }
    }
    table
}

fn transform(x: &[f64], y: &mut [f64], denominators: &[f64]) {
    let n = x.len();
    for i in 0..n {
        let start = i * n;
        let row = &denominators[start..start + n];
        let mut sum = 0.0;
        for j in 0..n {
            sum += x[j] / row[j];
        }
        y[i] = sum;
    }
}

// Approximate the spectral norm by power iteration on A^T A.
fn spectral(n: usize, seed: u64) -> u64 {
    let mut x = units(n, seed);
    let mut y = vec![0.0; n];
    let mut z = vec![0.0; n];
    let a = denominators(n, false);
    let t = denominators(n, true);
    for _ in 0..10 {
        transform(&x, &mut z, &a);
        transform(&z, &mut y, &t);
        transform(&y, &mut z, &a);
        transform(&z, &mut x, &t);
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
