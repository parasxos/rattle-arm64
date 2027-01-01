# SPDX-License-Identifier: Apache-2.0
"""Reads the text of `full-mir print` (dump/main.rt): the compiler's saved MIR, every declaration
and every function, crate by crate. Nothing is worked out here."""
import re

TOKEN = re.compile(r'"[^"]*"|\w+|[(){}\[\],:]')


def parse(text):
    """A `Debug` text: a number, a word, a list, or (name, arguments) or (name, fields)."""
    tokens = TOKEN.findall(text)
    size = len(tokens)

    def items(at, close):
        found = []
        while tokens[at] != close:
            value, at = one(at)
            found.append(value)
            at += tokens[at] == ","
        return found, at + 1

    def one(at):
        word = tokens[at]
        at += 1
        if word == "[":
            return items(at, "]")
        if word.isdigit():
            return int(word), at
        if at < size and tokens[at] == "(":
            arguments, at = items(at + 1, ")")
            return (word, arguments), at
        if at < size and tokens[at] == "{":
            fields = {}
            at += 1
            while tokens[at] != "}":
                key = tokens[at]
                fields[key], at = one(at + 2)
                at += tokens[at] == ","
            return (word, fields), at + 1
        return word, at

    value, end = one(0)
    if end != size:
        raise ValueError(f"can't read {text!r}")
    return value


def ident(value):
    """The number of an `ItemId { hash: N }`."""
    return value[1]["hash"]


def constant(text):
    """`(kind words... (child)...)` into a list: [kind, word, ..., child, ...]."""
    tokens = re.findall(r"ItemId \{ hash: \d+ \}|\w+\(\w+\)|\[[^\]]*\]|[()]|\w+", text)
    at = 0

    def one():
        nonlocal at
        at += 1
        found = []
        while tokens[at] != ")":
            if tokens[at] == "(":
                found.append(one())
            else:
                found.append(tokens[at])
                at += 1
        at += 1
        return found

    return one()


class Item:
    def __init__(self, number, crate):
        self.number, self.crate = number, crate
        self.terms, self.generics = [], 0


class Program:
    def __init__(self):
        self.crates, self.functions, self.types = [], {}, {}
        self.impls, self.statics, self.threadlocals, self.traits = {}, {}, {}, {}

    def read(self, path):
        here = crate = None
        with open(path, encoding="utf-8") as text:
            for line in text:
                line = line.rstrip("\n")
                word, _, rest = line.partition(" ")
                if word.isdigit():
                    here.body.append(rest)
                elif word == "term":
                    here.terms.append(rest.partition(" ")[2])
                elif word == "file":
                    crate = rest.rsplit("/", 1)[-1].removesuffix(".mir")
                    self.crates.append(crate)
                elif word == "function":
                    number, _, name = rest.partition(" ")
                    here = self.functions[int(number)] = Item(int(number), crate)
                    here.name, here.body = name.split('"')[1], []
                elif word == "generics":
                    here.generics = int(rest)
                elif word in ("parameters", "result", "variables", "entry", "parts"):
                    setattr(here, word, rest)
                elif word == "type":
                    here = self.types[int(rest)] = Item(int(rest), crate)
                    here.variants = []
                elif word == "variant":
                    here.variants.append(rest)
                elif word == "impl":
                    number, trait = map(int, rest.split())
                    here = self.impls[number] = Item(number, crate)
                    here.trait, here.methods, here.constants = trait, [], []
                elif word == "method":
                    function, _, arguments = rest.partition(" ")
                    here.methods.append((int(function), parse(arguments)))
                elif word == "constant":
                    here.constants.append(rest)
                elif word == "static":
                    number, _, tail = rest.partition(" ")
                    here = self.statics[int(number)] = Item(int(number), crate)
                    here.ty, _, writable = tail.rpartition(" ")
                    here.writable = writable == "true"
                elif word == "initial":
                    here.initial = rest
                elif word == "threadlocal":
                    number, _, tail = rest.partition(" ")
                    here = self.threadlocals[int(number)] = Item(int(number), crate)
                    here.ty = tail
                elif line:
                    raise ValueError(f"unknown line {line[:80]!r}")
        for impl in self.impls.values():
            self.traits.setdefault(impl.trait, impl)
