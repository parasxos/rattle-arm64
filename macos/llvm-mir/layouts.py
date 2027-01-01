# SPDX-License-Identifier: Apache-2.0
"""Types with their generic arguments filled in, and their layouts from the compiler's own layout
crate, which `full-mir layouts` (dump/main.rt) runs as a server. Nothing about a layout is worked out
here but the stride of an array's elements.

A type is a tuple: ("u"), ("b"), ("z"), ("Z"), ("p"), ("n"), ("i", "U8"), ("F", "Binary64"),
("M", "Binary64"), ("N", item, arguments), ("c", number), ("fa", element, length),
("fs", lane, count), ("mu", type), ("impl", item, arguments)."""
import subprocess

from mirfile import ident, parse


class Refused(Exception):
    """An operation that the translator doesn't have. The first word of the text names its kind."""


SCALARS = {"Unit": ("u",), "Bool": ("b",), "Usize": ("z",), "Isize": ("Z",),
           "RawPointer": ("p",), "NonNull": ("n",)}
INTS = ["U8", "U16", "U32", "U64", "U128", "I8", "I16", "I32", "I64", "I128"]


class Context:
    """One item's terms with its generic arguments."""

    def __init__(self, world, item, arguments):
        self.world, self.item, self.arguments = world, item, arguments
        self.known, self.terms = {}, {}
        if len(arguments) < item.generics:
            raise Refused(f"generic-arguments: {len(arguments)} given of {item.generics}")

    def term(self, index):
        if index < self.item.generics:
            return self.arguments[index]
        if index not in self.known:
            if index not in self.terms:
                self.terms[index] = parse(self.item.terms[index - self.item.generics])
            self.known[index] = self.world.term(self, self.terms[index])
        return self.known[index]

    def ty(self, value):
        """A parsed `Ty` of this item."""
        if isinstance(value, str):
            return SCALARS[value]
        name, words = value
        if name == "Term":
            return self.term(words[0])
        return ({"Int": "i", "Float": "F", "MaybeNan": "M"}[name], words[0])


class Layout:
    def __init__(self, size, align, tag=(0, 0), variants=()):
        self.size, self.align, self.tag, self.variants = size, align, tag, variants

    @property
    def stride(self):
        return (self.size + self.align - 1) // self.align * self.align


class World:
    def __init__(self, program, command):
        self.program = program
        self.server = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       text=True)
        self.layouts, self.contexts, self.partsof = {}, {}, {}

    def context(self, item, arguments):
        key = id(item), arguments
        if key not in self.contexts:
            self.contexts[key] = Context(self, item, arguments)
        return self.contexts[key]

    def term(self, context, term):
        if isinstance(term, str):
            raise Refused(f"term: {term}")
        name, words = term
        if name == "Type":
            return context.ty(words[0])
        if name == "FixedArray":
            return ("fa", context.ty(words[0]), words[1])
        if name == "FixedSimd":
            return ("fs", context.ty(words[0]), words[1])
        if name == "MaybeUninit":
            return ("mu", context.ty(words[0]))
        if name == "Named":
            return ("N", ident(words[0]), tuple(context.term(i) for i in words[1]))
        if name == "Const":
            return ("c", words[0])
        if name in ("Array", "Simd"):
            length = context.term(words[1])
            if length[0] != "c":
                raise Refused(f"term: a length that is {length[0]}")
            return ("fa" if name == "Array" else "fs", context.term(words[0]), length[1])
        if name == "Impl":
            return ("impl", ident(words[0]), tuple(context.term(i) for i in words[1]))
        if name == "Part":
            return self.part(context.term(words[0]), words[1])
        if name == "Apply":
            witness = context.term(words[0])
            if witness[0] != "impl":
                raise Refused("term: arguments applied to a witness that isn't known")
            return ("impl", witness[1], witness[2] + tuple(context.term(i) for i in words[1]))
        raise Refused(f"term: {name}")

    def impl(self, witness):
        if witness[0] != "impl" or witness[1] not in self.program.impls:
            raise Refused(f"witness: not an impl at hand ({witness[0]})")
        item = self.program.impls[witness[1]]
        return item, self.context(item, witness[2])

    def part(self, witness, index):
        item, context = self.impl(witness)
        if item.number not in self.partsof:
            self.partsof[item.number] = parse(item.parts)
        return context.term(self.partsof[item.number][index])

    def definition(self, ty):
        item = self.program.types.get(ty[1])
        if item is None:
            raise Refused(f"type: no declaration of {ty[1]}")
        return item, self.context(item, ty[2])

    def field(self, ty, variant, index):
        """The type of a field."""
        if ty[0] in ("fa", "fs"):
            return ty[1]
        if ty[0] == "mu":
            return ty[1]
        if ty[0] != "N":
            raise Refused(f"field: of a {ty[0]}")
        item, context = self.definition(ty)
        return context.ty(parse(item.variants[variant])[index])

    def offset(self, ty, variant, index):
        """A field's offset and type."""
        if ty[0] in ("fa", "fs"):
            return index * self.layout(ty[1]).stride, ty[1]
        if ty[0] == "mu":
            return 0, ty[1]
        layout = self.layout(ty)
        try:
            return layout.variants[variant][1][index], self.field(ty, variant, index)
        except IndexError:
            raise Refused(f"field: no offset for field {variant}:{index}") from None

    def layout(self, ty):
        found = self.layouts.get(ty)
        if found is None:
            found = self.layouts[ty] = self.ask(ty)
        return found

    def ask(self, ty):
        simple = {"u": 0, "b": 1, "z": 8, "Z": 8, "p": 8, "n": 8}
        if ty[0] in simple:
            return Layout(simple[ty[0]], max(simple[ty[0]], 1))
        if ty[0] == "i":
            size = int(ty[1][1:]) // 8
            return Layout(size, size)
        if ty[0] in ("F", "M"):
            size = 4 if ty[1] == "Binary32" else 8
            return Layout(size, size)
        terms, numbers = [], {}

        def scalar(inner):
            simple = {"u": "u", "b": "b", "z": "z", "Z": "Z", "p": "p", "n": "n"}
            if inner[0] in simple:
                return simple[inner[0]]
            if inner[0] == "i":
                return f"i {INTS.index(inner[1])}"
            if inner[0] in ("F", "M"):
                return inner[0] + inner[1][-2:]
            return f"T {add(inner)}"

        def add(inner):
            if inner in numbers:
                return numbers[inner]
            kind = inner[0]
            if kind in ("N", "impl"):
                given = [add(a) for a in inner[2]]
                word = "N" if kind == "N" else "I"
                text = f"{word} {inner[1]} {len(given)} {' '.join(map(str, given))}"
            elif kind == "c":
                text = f"c {inner[1]}"
            elif kind == "fa":
                text = f"f {scalar(inner[1])} {inner[2]}"
            elif kind == "fs":
                text = f"s {scalar(inner[1])} {inner[2]}"
            elif kind == "mu":
                text = f"m {scalar(inner[1])}"
            else:
                text = f"y {scalar(inner)}"
            terms.append(text)
            numbers[inner] = len(terms) - 1
            return len(terms) - 1

        add(ty)
        self.server.stdin.write(f"{len(terms)} {' '.join(terms)}\n")
        self.server.stdin.flush()
        words = self.server.stdout.readline().split()
        if not words or words[0] == "x":
            raise Refused(f"layout: the compiler's layout crate has none for a {ty[0]}")
        size, align = int(words[0]), int(words[1])
        if len(words) == 2:
            return Layout(size, align)
        tag, variants = (int(words[2]), int(words[3])), []
        at = 4
        while at < len(words):
            number = None if words[at + 1] == "-" else int(words[at + 1])
            at += 2
            offsets = []
            while at < len(words) and words[at] != "v":
                offsets.append(int(words[at]))
                at += 1
            variants.append((number, offsets))
        return Layout(size, align, tag, variants)
