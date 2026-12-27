// SPDX-License-Identifier: Apache-2.0

//! Calls through a `dyn` that Rust doesn't have: generic methods, and a method that wraps its object in another type
//! each time, so that the program has no last type. For rustc, `hidden.twin` takes the place of the marked lines,
//! with an `enum` instead of the `dyn`. The rest of the text is the same.

trait Labeled {
    fn label(&self) -> String;
}

trait Visitor {
    fn visit(&mut self, value: u32);
}

trait Tree: Labeled {
    /// No table can have this method's code, since only the caller knows `V`.
    fn walk<V: Visitor>(&self, visitor: &mut V) -> u32;

    fn mapped<T, F: Fn(u32) -> T>(&self, change: &F) -> Vec<T>;

    fn wrap(self: Box<Self>) -> Held;

    fn into_sum(self: Box<Self>) -> u64;
}

// Replaced for rustc, from here
type Held = Box<dyn Tree>;

trait Holdable: Tree + 'static {}

impl<T: Tree + 'static> Holdable for T {}

fn held<T: Holdable>(it: T) -> Held {
    Box::new(it)
}
// to here.

struct Leaf(u32);

/// Its size and alignment differ from those of the others.
#[repr(align(32))]
struct Branch {
    left: Held,
    own: u32,
    right: Held,
}

struct Wrapped<T>(u8, T);

impl Labeled for Leaf {
    fn label(&self) -> String { format!("{}", self.0) }
}

impl Tree for Leaf {
    fn walk<V: Visitor>(&self, visitor: &mut V) -> u32 {
        visitor.visit(self.0);
        1
    }

    fn mapped<T, F: Fn(u32) -> T>(&self, change: &F) -> Vec<T> { vec![change(self.0)] }

    fn wrap(self: Box<Self>) -> Held { held(Wrapped(1, *self)) }

    fn into_sum(self: Box<Self>) -> u64 { self.0 as u64 }
}

impl Labeled for Branch {
    fn label(&self) -> String { format!("({} {} {})", self.left.label(), self.own, self.right.label()) }
}

impl Tree for Branch {
    fn walk<V: Visitor>(&self, visitor: &mut V) -> u32 {
        let left = self.left.walk(visitor);
        visitor.visit(self.own);
        left + 1 + self.right.walk(visitor)
    }

    fn mapped<T, F: Fn(u32) -> T>(&self, change: &F) -> Vec<T> {
        let mut all = self.left.mapped(change);
        all.push(change(self.own));
        all.extend(self.right.mapped(change));
        all
    }

    fn wrap(self: Box<Self>) -> Held { held(Wrapped(2, *self)) }

    fn into_sum(self: Box<Self>) -> u64 {
        let Branch { left, own, right } = *self;
        sum_of(left) * 2 + own as u64 + sum_of(right) * 3
    }
}

impl<T: Holdable> Labeled for Wrapped<T> {
    fn label(&self) -> String { format!("{}[{}]", self.0, self.1.label()) }
}

impl<T: Holdable> Tree for Wrapped<T> {
    fn walk<V: Visitor>(&self, visitor: &mut V) -> u32 {
        visitor.visit(1000 + self.0 as u32);
        self.1.walk(visitor) + 1
    }

    fn mapped<T2, F: Fn(u32) -> T2>(&self, change: &F) -> Vec<T2> { self.1.mapped(&|it| change(it + 1)) }

    fn wrap(self: Box<Self>) -> Held { held(Wrapped(self.0 + 2, *self)) }

    fn into_sum(self: Box<Self>) -> u64 {
        let Wrapped(steps, inner) = *self;
        Box::new(inner).into_sum() * 10 + steps as u64
    }
}

struct Sum(u64);

struct Kept {
    last: Option<u32>,
    text: String,
}

impl Visitor for Sum {
    fn visit(&mut self, value: u32) { self.0 = self.0 * 3 + value as u64; }
}

impl Visitor for Kept {
    fn visit(&mut self, value: u32) {
        self.text += &format!("{value},");
        self.last = self.last.max(Some(value));
    }
}

// O3 leaves such calls, which take the box itself, to the baseline generator. So they are alone here.
#[inline(never)]
fn wrapped(it: Held) -> Held { it.wrap() }

#[inline(never)]
fn sum_of(it: Held) -> u64 { it.into_sum() }

#[inline(never)]
fn labels(it: &dyn Labeled) -> usize {
    it.label().len()
}

#[inline(never)]
fn show(it: &Held) {
    let (mut sum, mut kept) = (Sum(1), Kept { last: None, text: String::new() });
    let counts = (it.walk(&mut sum), it.walk(&mut kept));
    println!("{counts:?} {} {:?} {}", sum.0, kept.last, kept.text);
    println!("{:?} {:?}", it.mapped(&|value| value as f32 / 2.0), it.mapped(&|value| (value % 3 == 0, value as u8)));
    println!("{} {}", it.label(), labels(&**it));
}

fn main() {
    let n = std::env::args().nth(1).unwrap().parse::<u32>().unwrap();
    let low = held(Branch { left: held(Leaf(n)), own: 8, right: held(Leaf(5)) });
    let mut tree = held(Branch { left: low, own: n / 2, right: held(Leaf(4)) });
    show(&tree);
    for _ in 0..n % 5 + 2 {
        tree = wrapped(tree);
    }
    show(&tree);
    let mut leaf = held(Leaf(n));
    for _ in 0..n % 3 {
        leaf = wrapped(leaf);
    }
    show(&leaf);
    println!("{} {}", sum_of(tree), sum_of(leaf));
}
