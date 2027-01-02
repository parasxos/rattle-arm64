# SPDX-License-Identifier: Apache-2.0
"""Lowers MIR (mirfile.py) into LLVM IR, one copy of each function for each set of generic arguments.

Values stay in memory: every function is `void f(ptr result, ptr argument...)`, which isn't Rattle's
ABI. A witness that only runtime knows is a pointer to a table {parts, constants, methods} of this
translator's own. Whatever isn't handled is refused by name, and the function that holds it traps."""
import hashlib
import re

from layouts import Refused
from mirfile import constant, ident, parse

ABORTS = ["UserAbort", "StackOverflow", "HeapOverflow", "TypeOverflow", "TableOverflow"]
INPUTS = {2000: "@rt_input_bytes", 2001: "@rt_input_bounds", 2002: "@rt_input_pointers"}


def name_of(value):
    return value[0] if isinstance(value, tuple) else str(value)


def block(lines, at=0):
    """Statements from `lines[at]` up to the word that closes them."""
    found = []
    while at < len(lines):
        line = lines[at]
        word, _, rest = line.partition(" ")
        if word in ("end", "else", "arm", "last"):
            return found, at
        if word == "cond":
            yes, at = block(lines, at + 1)
            no, at = block(lines, at + 1)
            found.append(("cond", rest, yes, no))
        elif word == "switch":
            arms, at = [], at + 1
            while lines[at].startswith("arm "):
                keys = lines[at][4:]
                body, at = block(lines, at + 1)
                arms.append((keys, body))
            last, at = block(lines, at + 1)
            found.append(("switch", rest, arms, last))
        elif word in ("block", "loop", "witness", "storage"):
            body, at = block(lines, at + 1)
            found.append((word, rest, body))
        else:
            found.append(("plain", line))
        at += 1
    return found, at


def is_float(ty):
    return ty[0] in ("F", "M")


def is_signed(ty):
    return ty[0] == "Z" or ty[0] == "i" and ty[1].startswith("I")


class Builder:
    """What all the crates' modules share: which symbol is defined, and what couldn't be."""

    def __init__(self, program, world, syscalls):
        self.program, self.world, self.syscalls = program, world, syscalls
        self.names, self.defined, self.missing = {}, set(), []

    def name(self, kind, label, key):
        found = self.names.get((kind, key))
        if found is None:
            label = re.sub(r"[^A-Za-z0-9_.]+", ".", label)[:150]
            digest = hashlib.sha256(repr((kind, key)).encode()).hexdigest()[:10]
            found = self.names[kind, key] = f'@"{kind}.{label}.{digest}"'
        return found


class Module:
    def __init__(self, builder, crate):
        self.builder, self.crate = builder, crate
        self.program, self.world = builder.program, builder.world
        self.text, self.todo, self.here, self.used, self.declares = [], [], set(), {}, set()
        self.functions = 0

    def want(self, symbol, kind, data):
        """Notes that this module uses `symbol`, and defines it here if no module has."""
        self.used.setdefault(symbol, kind)
        if symbol not in self.builder.defined:
            self.builder.defined.add(symbol)
            self.here.add(symbol)
            self.todo.append((kind, symbol, data))
        return symbol

    def function(self, number, arguments):
        item = self.program.functions.get(number)
        if item is None:
            raise Refused(f"extern-function: no MIR for function {number}")
        arguments = tuple(arguments)
        if len(arguments) != item.generics:
            if len(arguments) < item.generics:
                raise Refused(f"generic-arguments: {item.name} takes {item.generics}")
            arguments = arguments[:item.generics]
        symbol = self.builder.name("fn", item.name, (number, arguments))
        return self.want(symbol, "function", (item, arguments))

    def typeinfo(self, ty):
        symbol = self.builder.name("ty", ty[0], ty)
        return self.want(symbol, "typeinfo", ty)

    def witness(self, value):
        """The global that stands for a concrete impl or type."""
        if value[0] == "impl":
            item, _ = self.world.impl(value)
            symbol = self.builder.name("tbl", "impl", value)
            return self.want(symbol, "table", value)
        if value[0] == "c":
            raise Refused("witness: a const is no witness")
        return self.typeinfo(value)

    def static(self, number):
        if number in INPUTS:
            self.declares.add(f"{INPUTS[number]} = external global [0 x i8]")
            return INPUTS[number]
        item = self.program.statics.get(number)
        if item is None:
            raise Refused(f"static: no declaration of {number}")
        symbol = self.builder.name("static", str(number), number)
        return self.want(symbol, "static", item)

    def threadlocal(self, number):
        item = self.program.threadlocals.get(number)
        if item is None:
            raise Refused(f"thread-local: no declaration of {number}")
        symbol = self.builder.name("tls", str(number), number)
        return self.want(symbol, "threadlocal", item)

    def refused(self, where, reason):
        self.builder.missing.append((self.crate, where, str(reason)))

    # Data.

    def data(self, symbol, writable, size, align, relocations, content, attributes=""):
        """A global of `content` bytes with symbols at some offsets."""
        parts, values, at = [], [], 0
        for offset, (target, addend) in sorted(relocations.items()):
            if offset > at:
                parts.append(f"[{offset - at} x i8]")
                values.append(f"[{offset - at} x i8] {text_of(content[at:offset])}")
            value = target if not addend else f"getelementptr (i8, ptr {target}, i64 {addend})"
            parts.append("ptr")
            values.append(f"ptr {value}")
            at = offset + 8
        if size > at or not parts:
            rest = size - at
            parts.append(f"[{rest} x i8]")
            values.append(f"[{rest} x i8] {text_of(content[at:size])}")
        kind = "global" if writable else "constant"
        self.text.append(f"{symbol} = {attributes}{kind} <{{ {', '.join(parts)} }}> "
                         f"<{{ {', '.join(values)} }}>, align {max(align, 8)}")

    def constant(self, context, value, ty, content, relocations, at):
        """Writes a constant of type `ty` at `content[at:]`."""
        kind = value[0]
        layout = self.world.layout(ty)
        if kind == "s":
            content[at:at + layout.size] = (int(value[2]) % (1 << 8 * layout.size)).to_bytes(
                layout.size, "little")
        elif kind == "a":
            variant, fields = int(value[2]), value[3:]
            if ty[0] == "N":
                offset, size = layout.tag
                number = layout.variants[variant][0]
                if size and number is not None:
                    content[at + offset:at + offset + size] = number.to_bytes(size, "little")
            for index, field in enumerate(fields):
                offset, inner = self.world.offset(ty, variant, index)
                self.constant(context, field, inner, content, relocations, at + offset)
        elif kind == "r":
            count, element = int(value[2]), value[3]
            inner = self.world.field(ty, 0, 0)
            stride = self.world.layout(inner).stride
            for index in range(count):
                self.constant(context, element, inner, content, relocations, at + index * stride)
        elif kind == "f":
            arguments = [context.term(i) for i in parse(value[2])] if len(value) > 2 else []
            relocations[at] = (self.function(int(value[1]), arguments), 0)
        elif kind == "t":
            relocations[at] = (self.witness(context.term(int(value[1]))), 0)
        elif kind == "p":
            relocations[at] = (self.static(int(value[1])), int(value[2]))
        else:
            raise Refused(f"constant: {kind}")

    def define_static(self, symbol, item):
        context = self.world.context(item, ())
        ty = context.ty(parse(item.ty))
        layout = self.world.layout(ty)
        content, relocations = bytearray(layout.size), {}
        self.constant(context, constant(item.initial), ty, content, relocations, 0)
        self.data(symbol, item.writable, layout.size, layout.align, relocations, content)

    def define_table(self, symbol, value):
        item, context = self.world.impl(value)
        label = symbol[1:]
        parts = []
        for index in range(len(parse(item.parts))):
            parts.append(self.witness(self.world.part(value, index)))
        methods = []
        for number, arguments in item.methods:
            try:
                methods.append(self.function(number, [context.term(i) for i in arguments]))
            except Refused as reason:
                self.refused(f"table of {label}", f"table-method: {reason}")
                methods.append("@rt_unbuilt")
        constants = []
        for index, text in enumerate(item.constants):
            try:
                constants.append(self.impl_constant(context, parse(text)))
            except Refused as reason:
                self.refused(f"table of {label}", f"table-constant: {reason}")
                constants.append("null")
        for stem, entries in (("parts", parts), ("constants", constants), ("methods", methods)):
            listed = ", ".join(f"ptr {e}" for e in entries)
            self.text.append(f'{symbol[:-1]}.{stem}" = internal constant [{len(entries)} x ptr] '
                             f"[{listed}]")
        words = ", ".join(f'ptr {symbol[:-1]}.{stem}"' for stem in ("parts", "constants", "methods"))
        self.text.append(f"{symbol} = constant [3 x ptr] [{words}]")

    def impl_constant(self, context, value):
        """The global that holds an impl's constant."""
        kind, words = value
        if kind == "InStatic":
            return self.static(ident(words[0]))
        if kind == "ConstParameter":
            number = context.term(words[0])
            symbol = self.builder.name("const", str(number[1]), number)
            return self.want(symbol, "number", number[1])
        witness = context.term(words[0])
        item, inner = self.world.impl(witness)
        return self.impl_constant(inner, parse(item.constants[words[2]]))

    # Definitions.

    def translate(self):
        """All the crate's functions that have no generic parameter, its statics, and what they reach."""
        for item in self.program.functions.values():
            if item.crate == self.crate and not item.generics:
                self.function(item.number, ())
        for number, item in self.program.statics.items():
            if item.crate == self.crate:
                self.static(number)
        done = 0
        while done < len(self.todo):
            kind, symbol, data = self.todo[done]
            done += 1
            if kind == "function":
                self.define_function(symbol, *data)
            elif kind == "typeinfo":
                layout = self.world.layout(data)
                self.text.append(f"{symbol} = constant [2 x i64] [i64 {layout.size}, i64 {layout.align}]")
            elif kind == "number":
                self.text.append(f"{symbol} = constant i64 {data}")
            elif kind == "threadlocal":
                context = self.world.context(data, ())
                layout = self.world.layout(context.ty(parse(data.ty)))
                self.text.append(f"{symbol} = thread_local global [{layout.size} x i8] "
                                 f"zeroinitializer, align {max(layout.align, 8)}")
            else:
                try:
                    (self.define_static if kind == "static" else self.define_table)(symbol, data)
                except Refused as reason:
                    self.refused(symbol, reason)
                    self.text.append(f"{symbol} = global [64 x i8] zeroinitializer")

    def define_function(self, symbol, item, arguments):
        self.functions += 1
        body = None
        try:
            body = Body(self, symbol, item, arguments)
            self.text.append(body.emit())
        except Refused as reason:
            self.refused(item.name, reason)
            words = ", ".join(["ptr"] * (1 + (body.parameters if body else count(item.parameters))))
            why = f"{item.name}: {reason}".encode()[:300] + b"\0"
            name = f'{symbol[:-1]}.why"'
            self.text.append(f"{name} = internal constant [{len(why)} x i8] {text_of(why)}\n\n"
                             f"define void {symbol}({words}) {{\n"
                             f"  call void @rt_unbuilt(ptr {name})\n  unreachable\n}}")

    def emit(self):
        self.translate()
        outside = []
        for symbol, kind in self.used.items():
            if symbol not in self.here:
                if kind == "function":
                    outside.append(f"declare void {symbol}()")
                else:
                    kind = "thread_local global" if kind == "threadlocal" else "external global"
                    kind = "external thread_local global" if "tls." in symbol else "external global"
                    outside.append(f"{symbol} = {kind} [0 x i8]")
        return "\n\n".join([*sorted(self.declares), *outside, *self.text, RUNTIME]) + "\n"


def count(text):
    return len(parse(text))


def text_of(content):
    if not any(content):
        return "zeroinitializer"
    return 'c"' + "".join(f"\\{b:02X}" for b in content) + '"'


RUNTIME = """declare void @rt_unbuilt(ptr)
declare void @rt_abort(i32)
declare i64 @rt_call(i64, i64, i64, i64, i64, i64, i64, i64)
declare void @rt_wait(ptr, i32, i64)
declare void @rt_wake(ptr, i32)
declare i8 @rt_spawn(ptr, ptr, i64)
declare ptr @rt_map(i64)
declare void @rt_unmap(ptr, i64)
declare ptr @rt_remap(ptr, i64, i64)
declare i32 @memcmp(ptr, ptr, i64)
declare void @llvm.memcpy.p0.p0.i64(ptr, ptr, i64, i1)
declare void @llvm.memmove.p0.p0.i64(ptr, ptr, i64, i1)
declare void @llvm.memset.p0.i64(ptr, i8, i64, i1)"""


BINARY = {"Add": "add", "Sub": "sub", "Mul": "mul", "BitAnd": "and", "BitOr": "or", "BitXor": "xor"}
FBINARY = {"Add": "fadd", "Sub": "fsub", "Mul": "fmul", "Div": "fdiv", "Rem": "frem"}
FCALL = {"Min": "minnum", "Max": "maxnum", "Minimum": "minimum", "Maximum": "maximum",
         "CopySign": "copysign"}
ICMP = {"Eq": ("eq", "eq"), "Ne": ("ne", "ne"), "Lt": ("slt", "ult"), "Le": ("sle", "ule"),
        "Gt": ("sgt", "ugt"), "Ge": ("sge", "uge")}
FCMP = {"Eq": "oeq", "Ne": "une", "Lt": "olt", "Le": "ole", "Gt": "ogt", "Ge": "oge"}
ORDERS = {"AcquireRelease": ("acquire", "release", "acq_rel"), "SeqCst": ("seq_cst",) * 3}
RMW = {"Add": "add", "Sub": "sub", "BitAnd": "and", "BitOr": "or", "BitXor": "xor",
       "BitNand": "nand"}
BOOL = ("b",)
# The forms of the compiler's table of calls (aarch64/runtime/src/calls.rt) that runtime.c makes.
FORM_NAMES = {0: "PLAIN"}
FORMS = {}


class Body:
    def __init__(self, module, symbol, item, arguments):
        self.module, self.symbol, self.item = module, symbol, item
        self.world = module.world
        self.context = self.world.context(item, arguments)
        given = parse(item.parameters)
        self.parameters = len(given)
        self.locals = given + parse(item.variables)
        self.allocas, self.lines, self.used, self.count, self.dead = [], [], {}, 0, False
        self.targets, self.lane = [], None

    def refuse(self, what):
        raise Refused(what)

    # Instructions.

    def new(self, stem="v"):
        self.count += 1
        return f"%{stem}{self.count}"

    def put(self, line):
        if self.dead:
            self.label(self.new("dead"))
        self.lines.append(f"  {line}")

    def end(self, line):
        self.put(line)
        self.dead = True

    def label(self, name):
        self.lines.append(f"{name[1:]}:")
        self.dead = False

    def value(self, line):
        name = self.new()
        self.put(f"{name} = {line}")
        return name

    def intrinsic(self, result, name, *arguments):
        """A call of an LLVM intrinsic, each argument as (type, value)."""
        types = ", ".join(t for t, _ in arguments)
        self.module.declares.add(f"declare {result} @{name}({types})")
        words = ", ".join(f"{t} {v}" for t, v in arguments)
        if result == "void":
            self.put(f"call void @{name}({words})")
            return None
        return self.value(f"call {result} @{name}({words})")

    def alloca(self, size, align):
        name = self.new("s")
        self.allocas.append(f"  {name} = alloca [{size} x i8], align {max(align, 1)}")
        return name

    def at(self, address, offset):
        if not offset:
            return address
        return self.value(f"getelementptr i8, ptr {address}, i64 {offset}")

    def copy(self, to, source, size):
        if size:
            self.put(f"call void @llvm.memcpy.p0.p0.i64(ptr {to}, ptr {source}, i64 {size}, i1 false)")

    def load(self, kind, address):
        return self.value(f"load {kind}, ptr {address}, align 1")

    def store(self, kind, value, address):
        self.put(f"store {kind} {value}, ptr {address}, align 1")

    # Locals and operands.

    def layout(self, ty):
        return self.world.layout(ty)

    def scalar(self, value):
        """The type an operation names. In a lane-wise one, a vector's type stands for its lane's."""
        ty = self.context.ty(value)
        return ty[1] if self.lane is not None and ty[0] == "fs" else ty

    def local(self, index):
        """The address and the type of a local."""
        if index not in self.used:
            ty = self.context.ty(self.locals[index])
            layout = self.layout(ty)
            self.used[index] = (self.alloca(layout.size, layout.align), ty)
        return self.used[index]

    def lanes(self, address, ty):
        """In a lane-wise operation, a vector operand stands for its lane."""
        if self.lane is not None and ty[0] == "fs":
            return self.at(address, self.lane * self.layout(ty[1]).stride), ty[1]
        return address, ty

    def operand(self, operand):
        kind, words = operand
        if kind == "Copy":
            return self.lanes(*self.local(words[0]))
        if kind not in ("Constant", "WideConstant"):
            self.refuse(f"operand: {kind}")
        ty = self.context.ty(words[0])
        layout = self.layout(ty)
        address = self.alloca(layout.size, layout.align)
        if layout.size in (1, 2, 4, 8, 16):
            self.store(f"i{8 * layout.size}", words[1], address)
        elif layout.size:
            if words[1]:
                self.refuse(f"operand: a constant of {layout.size} bytes that isn't zero")
            self.put(f"call void @llvm.memset.p0.i64(ptr {address}, i8 0, i64 {layout.size}, i1 false)")
        return self.lanes(address, ty)

    def integer(self, operand):
        """The type, LLVM type and value of a scalar operand, read as bits."""
        address, ty = self.operand(operand)
        size = self.layout(ty).size
        if size not in (1, 2, 4, 8, 16):
            self.refuse(f"operand: a {ty[0]} of {size} bytes used as a scalar")
        kind = f"i{8 * size}"
        return ty, kind, self.load(kind, address)

    def floating(self, operand):
        ty, kind, value = self.integer(operand)
        word = "float" if kind == "i32" else "double"
        return word, self.value(f"bitcast {kind} {value} to {word}")

    def pointer(self, operand):
        return self.load("ptr", self.operand(operand)[0])

    def extend(self, value, kind, wide, signed):
        if kind == wide:
            return value
        if int(kind[1:]) > int(wide[1:]):
            return self.value(f"trunc {kind} {value} to {wide}")
        return self.value(f"{'sext' if signed else 'zext'} {kind} {value} to {wide}")

    def word(self, operand):
        """A scalar operand as an i64, extended by its signedness."""
        ty, kind, value = self.integer(operand)
        return self.extend(value, kind, "i64", is_signed(ty))

    def number(self, to, into, value, kind="i64"):
        """Stores a number into a destination of whatever width it has."""
        size = self.layout(into).size
        if size:
            self.store(f"i{8 * size}", self.extend(value, kind, f"i{8 * size}", False), to)

    def floated(self, to, value, word):
        kind = "i32" if word == "float" else "i64"
        self.store(kind, self.value(f"bitcast {word} {value} to {kind}"), to)

    def boolean(self, to, bit):
        self.store("i8", self.value(f"zext i1 {bit} to i8"), to)

    def place(self, place):
        words = place[1]
        ty = self.context.ty(words["ty"])
        address = self.pointer(words["pointer"])
        for projection in words["projections"]:
            kind = name_of(projection)
            if kind == "Field":
                offset, ty = self.world.offset(ty, *projection[1])
                address = self.at(address, offset)
            elif kind in ("Element", "Further"):
                index = self.word(projection[1][0])
                if kind == "Element":
                    if ty[0] not in ("fa", "fs"):
                        self.refuse(f"projection: an element of a {ty[0]}")
                    ty = ty[1]
                offset = self.value(f"mul i64 {index}, {self.layout(ty).stride}")
                address = self.value(f"getelementptr i8, ptr {address}, i64 {offset}")
            elif kind != "Unaligned":
                self.refuse(f"projection: {kind}")
        return address, ty

    def variant(self, address, ty):
        """The index of the variant that the value at `address` holds."""
        layout = self.layout(ty)
        offset, size = layout.tag
        untagged = [v for v, (number, _) in enumerate(layout.variants) if number is None]
        found = str(untagged[0] if untagged else 0)
        if not size:
            return found
        tag = self.load(f"i{8 * size}", self.at(address, offset))
        for variant, (number, _) in enumerate(layout.variants):
            if number is not None:
                same = self.value(f"icmp eq i{8 * size} {tag}, {number}")
                found = self.value(f"select i1 {same}, i32 {variant}, i32 {found}")
        return found

    # Witnesses.

    def witness(self, argument):
        """A pointer to the table or the type that a generic argument stands for."""
        kind, words = argument
        if kind == "Known":
            return self.module.witness(self.context.term(words[0]))
        if kind == "FromTable":
            return self.pointer(words[0])
        table = self.pointer(words[0])
        parts = self.load("ptr", table)
        return self.load("ptr", self.value(f"getelementptr ptr, ptr {parts}, i64 {words[1]}"))

    def size_of(self, argument, which):
        kind, words = argument
        if kind == "Known":
            value = self.context.term(words[0])
            if value[0] == "impl":
                self.refuse("witness: the size of an impl")
            layout = self.layout(value)
            return str(layout.size if which == 0 else layout.align)
        return self.load("i64", self.value(f"getelementptr i64, ptr {self.witness(argument)}, i64 {which}"))

    def known_arguments(self, arguments):
        found = []
        for argument in arguments:
            kind, words = argument
            if kind != "Known":
                self.refuse(f"runtime-witness: as a generic argument ({kind})")
            found.append(self.context.term(words[0]))
        return found

    def method(self, item, context, index, own):
        number, given = item.methods[index]
        return self.module.function(number, [context.term(i) for i in given] + own)

    def callee(self, function):
        kind, words = function
        if kind == "Function":
            return self.module.function(ident(words[0]), self.known_arguments(words[1]))
        if kind == "Indirect":
            return self.pointer(words[0])
        if kind != "Method":
            self.refuse(f"callee: {kind}")
        witness, _, index, own = words
        if name_of(witness) == "Known":
            value = self.context.term(witness[1][0])
            item, context = self.world.impl(value)
            return self.method(item, context, index, self.known_arguments(own))
        if own:
            self.refuse("runtime-witness: a generic method called through a table")
        table = self.witness(witness)
        methods = self.load("ptr", self.value(f"getelementptr ptr, ptr {table}, i64 2"))
        return self.load("ptr", self.value(f"getelementptr ptr, ptr {methods}, i64 {index}"))

    # Values.

    def arithmetic(self, op, ty, left, right, kind):
        """An integer operation of two values of LLVM type `kind`: the result and its type."""
        name, mode = name_of(op), op[1][0] if isinstance(op, tuple) else None
        signed = is_signed(ty)
        if name in ("Add", "Sub") and mode == "Saturating":
            stem = f"llvm.{'s' if signed else 'u'}{BINARY[name]}.sat.{kind}"
            return self.intrinsic(kind, stem, (kind, left), (kind, right)), kind
        if name == "Mul" and mode == "Saturating":
            bits = int(kind[1:])
            pair = self.intrinsic(f"{{{kind}, i1}}", f"llvm.{'s' if signed else 'u'}mul.with.overflow.{kind}",
                                  (kind, left), (kind, right))
            low = self.value(f"extractvalue {{{kind}, i1}} {pair}, 0")
            over = self.value(f"extractvalue {{{kind}, i1}} {pair}, 1")
            if signed:
                signs = self.value(f"xor {kind} {left}, {right}")
                negative = self.value(f"icmp slt {kind} {signs}, 0")
                limit = self.value(f"select i1 {negative}, {kind} {-1 << bits - 1}, {kind} {(1 << bits - 1) - 1}")
            else:
                limit = "-1"
            return self.value(f"select i1 {over}, {kind} {limit}, {kind} {low}"), kind
        if name in BINARY:
            return self.value(f"{BINARY[name]} {kind} {left}, {right}"), kind
        if name == "BitNand":
            both = self.value(f"and {kind} {left}, {right}")
            return self.value(f"xor {kind} {both}, -1"), kind
        if name in ("Div", "Rem"):
            op = ("s" if signed else "u") + name.lower().replace("div", "div")
            if not signed:
                return self.value(f"{op} {kind} {left}, {right}"), kind
            # `MIN / -1` has no result in LLVM: divide by 1 there and negate.
            minus = self.value(f"icmp eq {kind} {right}, -1")
            safe = self.value(f"select i1 {minus}, {kind} 1, {kind} {right}")
            found = self.value(f"{op} {kind} {left}, {safe}")
            if name == "Rem":
                return found, kind
            negated = self.value(f"sub {kind} 0, {left}")
            if mode == "Saturating":
                negated = self.intrinsic(kind, f"llvm.ssub.sat.{kind}", (kind, "0"), (kind, left))
            return self.value(f"select i1 {minus}, {kind} {negated}, {kind} {found}"), kind
        if name in ("Min", "Max", "Minimum", "Maximum"):
            stem = f"llvm.{'s' if signed else 'u'}{name[:3].lower()}.{kind}"
            return self.intrinsic(kind, stem, (kind, left), (kind, right)), kind
        if name in ("Shl", "Shr"):
            if mode == "Saturating":
                self.refuse("binary: a saturating shift")
            amount = self.value(f"and {kind} {right}, {int(kind[1:]) - 1}")
            op = "shl" if name == "Shl" else "ashr" if signed else "lshr"
            return self.value(f"{op} {kind} {left}, {amount}"), kind
        if name in ("RotateLeft", "RotateRight"):
            stem = f"llvm.fsh{'l' if name == 'RotateLeft' else 'r'}.{kind}"
            return self.intrinsic(kind, stem, (kind, left), (kind, left), (kind, right)), kind
        if name in ICMP:
            bit = self.value(f"icmp {ICMP[name][0 if signed else 1]} {kind} {left}, {right}")
            return self.value(f"zext i1 {bit} to i8"), "i8"
        if name == "ThreeWay":
            less = self.value(f"icmp {'slt' if signed else 'ult'} {kind} {left}, {right}")
            same = self.value(f"icmp eq {kind} {left}, {right}")
            rest = self.value(f"select i1 {same}, i8 0, i8 1")
            return self.value(f"select i1 {less}, i8 -1, i8 {rest}"), "i8"
        self.refuse(f"binary: {name}")

    def binary(self, to, into, op, ty, first, second):
        name = name_of(op)
        if is_float(ty):
            word, left = self.floating(first)
            _, right = self.floating(second)
            suffix = "f32" if word == "float" else "f64"
            if name in FBINARY:
                self.floated(to, self.value(f"{FBINARY[name]} {word} {left}, {right}"), word)
            elif name in FCALL:
                found = self.intrinsic(word, f"llvm.{FCALL[name]}.{suffix}", (word, left), (word, right))
                self.floated(to, found, word)
            elif name in FCMP:
                self.boolean(to, self.value(f"fcmp {FCMP[name]} {word} {left}, {right}"))
            else:
                self.refuse(f"binary: {name} of floats")
            return
        _, kind, left = self.integer(first)
        other, width, right = self.integer(second)
        right = self.extend(right, width, kind, False)
        value, made = self.arithmetic(op, ty, left, right, kind)
        self.number(to, into, value, made)

    def unary(self, to, into, op, ty, operand):
        name = name_of(op)
        if is_float(ty):
            word, value = self.floating(operand)
            suffix = "f32" if word == "float" else "f64"
            if name == "Neg":
                self.floated(to, self.value(f"fneg {word} {value}"), word)
            elif name == "IsNan":
                self.boolean(to, self.value(f"fcmp uno {word} {value}, {value}"))
            elif name in ("Abs", "Sqrt"):
                stem = "fabs" if name == "Abs" else "sqrt"
                self.floated(to, self.intrinsic(word, f"llvm.{stem}.{suffix}", (word, value)), word)
            elif name == "Canonical":
                nan = self.value(f"fcmp uno {word} {value}, {value}")
                quiet = "0x7FF8000000000000"
                self.floated(to, self.value(f"select i1 {nan}, {word} {quiet}, {word} {value}"), word)
            elif name == "ToWhole":
                stem = {"TowardZero": "trunc", "TowardNegative": "floor", "TowardPositive": "ceil",
                        "TiesAway": "round", "TiesEven": "roundeven"}[op[1][1]]
                self.floated(to, self.intrinsic(word, f"llvm.{stem}.{suffix}", (word, value)), word)
            else:
                self.refuse(f"unary: {name} of a float")
            return
        _, kind, value = self.integer(operand)
        if name == "Neg":
            found = self.value(f"sub {kind} 0, {value}")
        elif name == "Not":
            found = self.value(f"xor {kind} {value}, {1 if ty == BOOL else -1}")
        elif name == "Abs":
            found = self.intrinsic(kind, f"llvm.abs.{kind}", (kind, value), ("i1", "false"))
            if op[1][0] == "Saturating":
                least = self.value(f"icmp eq {kind} {value}, {-1 << int(kind[1:]) - 1}")
                found = self.value(f"select i1 {least}, {kind} {(1 << int(kind[1:]) - 1) - 1}, {kind} {found}")
        elif name in ("LeadingZeros", "TrailingZeros"):
            stem = "ctlz" if name == "LeadingZeros" else "cttz"
            found = self.intrinsic(kind, f"llvm.{stem}.{kind}", (kind, value), ("i1", "false"))
        elif name == "CountOnes":
            found = self.intrinsic(kind, f"llvm.ctpop.{kind}", (kind, value))
        elif name == "SwapBytes":
            found = value if kind == "i8" else self.intrinsic(kind, f"llvm.bswap.{kind}", (kind, value))
        elif name == "ReverseBits":
            found = self.intrinsic(kind, f"llvm.bitreverse.{kind}", (kind, value))
        else:
            self.refuse(f"unary: {name}")
        self.number(to, into, found, kind)

    def cast(self, to, into, source, operand, saturating):
        if is_float(source):
            word, value = self.floating(operand)
            if is_float(into):
                wide = "float" if self.layout(into).size == 4 else "double"
                if wide != word:
                    op = "fpext" if wide == "double" else "fptrunc"
                    value = self.value(f"{op} {word} {value} to {wide}")
                self.floated(to, value, wide)
                return
            kind = f"i{8 * self.layout(into).size}"
            stem = f"llvm.fpto{'s' if is_signed(into) else 'u'}i.sat.{kind}.{'f32' if word == 'float' else 'f64'}"
            self.store(kind, self.intrinsic(kind, stem, (word, value)), to)
            return
        _, kind, value = self.integer(operand)
        if is_float(into):
            wide = "float" if self.layout(into).size == 4 else "double"
            self.floated(to, self.value(f"{'s' if is_signed(source) else 'u'}itofp {kind} {value} to {wide}"), wide)
            return
        large = f"i{8 * self.layout(into).size}"
        if saturating:
            bits, signed = 8 * self.layout(into).size, is_signed(into)
            low, high = (-(1 << bits - 1), (1 << bits - 1) - 1) if signed else (0, (1 << bits) - 1)
            value = self.extend(value, kind, "i130", is_signed(source))
            value = self.intrinsic("i130", "llvm.smax.i130", ("i130", value), ("i130", str(low)))
            value = self.intrinsic("i130", "llvm.smin.i130", ("i130", value), ("i130", str(high)))
            kind = "i130"
        if self.layout(into).size:
            self.store(large, self.extend(value, kind, large, is_signed(source)), to)

    def assign(self, index, rvalue):
        to, into = self.local(index)
        if name_of(rvalue) == "Intrinsic":
            self.intrinsic_value(to, into, *rvalue[1])
        else:
            self.rvalue(to, into, rvalue)

    def same(self, to, source, into, ty):
        size = self.layout(ty).size
        if self.layout(into).size != size:
            self.refuse(f"layout: {size} bytes go into {self.layout(into).size}")
        self.copy(to, source, size)

    def rvalue(self, to, into, rvalue):
        kind, words = rvalue
        if kind == "Operand":
            source, ty = self.operand(words[0])
            self.same(to, source, into, ty)
        elif kind == "Unary":
            self.unary(to, into, words[0], self.scalar(words[1]), words[2])
        elif kind == "Binary":
            self.binary(to, into, words[0], self.scalar(words[1]), words[2], words[3])
        elif kind == "MulAdd":
            ty = self.scalar(words[1])
            if is_float(ty):
                word, a = self.floating(words[2])
                _, b = self.floating(words[3])
                _, c = self.floating(words[4])
                suffix = "f32" if word == "float" else "f64"
                found = self.intrinsic(word, f"llvm.fma.{suffix}", (word, a), (word, b), (word, c))
                self.floated(to, found, word)
            else:
                _, k, a = self.integer(words[2])
                _, _, b = self.integer(words[3])
                _, _, c = self.integer(words[4])
                self.number(to, into, self.value(f"add {k} {self.value(f'mul {k} {a}, {b}')}, {c}"), k)
        elif kind in ("Cast", "TruncatingCast", "SaturatingCast", "RoundingCast"):
            source, target, operand = words[-3:]
            self.cast(to, into, self.scalar(source), operand, kind == "SaturatingCast")
        elif kind in ("BitCast", "ChooseBits"):
            source, ty = self.operand(words[-1])
            self.same(to, source, into, ty)
        elif kind == "Construct":
            ty, variant, operands = self.context.ty(words[0]), words[1], words[2]
            layout = self.layout(ty)
            if layout.size != self.layout(into).size:
                self.refuse("layout: a construction of another size than its destination")
            if ty[0] == "N" and layout.variants:
                offset, size = layout.tag
                number = layout.variants[variant][0]
                if size and number is not None:
                    self.store(f"i{8 * size}", number, self.at(to, offset))
            for index, operand in enumerate(operands):
                source, given = self.operand(operand)
                offset, inner = self.world.offset(ty, variant, index)
                self.copy(self.at(to, offset), source, self.layout(given).size)
        elif kind == "Extract":
            address, ty = self.operand(words[0])
            offset, inner = self.world.offset(ty, words[1], words[2])
            self.same(to, self.at(address, offset), into, inner)
        elif kind == "Load":
            source, ty = self.place(words[0])
            self.same(to, source, into, ty)
        elif kind == "AddressOf":
            self.store("ptr", self.place(words[0])[0], to)
        elif kind in ("VariantAt", "VariantOf"):
            of = self.place if kind == "VariantAt" else self.operand
            self.number(to, into, self.variant(*of(words[0])), "i32")
        elif kind in ("SizeOf", "AlignOf"):
            layout = self.layout(self.context.ty(words[0]))
            self.number(to, into, str(layout.size if kind == "SizeOf" else layout.align))
        elif kind in ("SizeFrom", "AlignFrom"):
            self.number(to, into, self.size_of(words[0], 0 if kind == "SizeFrom" else 1))
        elif kind == "ConstValue":
            value = self.context.term(words[0])
            if value[0] != "c":
                self.refuse("term: a const value that isn't a number")
            self.number(to, into, str(value[1]), "i64" if value[1] < 1 << 64 else "i128")
        elif kind == "IsSame":
            first, second = self.witness(words[0]), self.witness(words[1])
            self.boolean(to, self.value(f"icmp eq ptr {first}, {second}"))
        elif kind == "FunctionPointer":
            self.store("ptr", self.callee(words[0]), to)
        elif kind == "TablePointer":
            self.store("ptr", self.module.witness(self.context.term(words[0])), to)
        elif kind == "StaticPointer":
            self.store("ptr", self.module.static(ident(words[0])), to)
        elif kind == "ThreadLocalPointer":
            symbol = self.module.threadlocal(ident(words[0]))
            found = self.intrinsic("ptr", "llvm.threadlocal.address.p0", ("ptr", symbol))
            self.store("ptr", found, to)
        else:
            self.refuse(f"value: {kind}")

    # Intrinsics.

    def intrinsic_value(self, to, into, name, operands):
        kind = name_of(name)
        words = name[1] if isinstance(name, tuple) else []
        ops = operands
        if kind in ("Transmute", "BlackBox", "Addr", "ExposeProvenance", "WithExposedProvenance"):
            source, ty = self.operand(ops[0])
            self.same(to, source, into, ty)
        elif kind == "WithAddr":
            self.store("i64", self.word(ops[1]), to)
        elif kind == "Select":
            _, k, condition = self.integer(ops[0])
            bit = self.value(f"trunc {k} {condition} to i1")
            first, second = self.operand(ops[1])[0], self.operand(ops[2])[0]
            chosen = self.value(f"select i1 {bit}, ptr {first}, ptr {second}")
            self.copy(to, chosen, self.layout(into).size)
        elif kind == "Repeat":
            source, ty = self.operand(ops[0])
            if into[0] != "fa":
                self.refuse(f"intrinsic: Repeat into a {into[0]}")
            self.repeat(to, source, self.layout(ty).stride, into[2])
        elif kind in ("Offset", "Distance"):
            if kind == "Offset":
                base, bytes_ = self.pointer(ops[0]), self.word(ops[1])
                self.store("ptr", self.value(f"getelementptr i8, ptr {base}, i64 {bytes_}"), to)
            else:
                first, second = self.word(ops[0]), self.word(ops[1])
                self.store("i64", self.value(f"sub i64 {first}, {second}"), to)
        elif kind in ("SpinLoop", "Prefetch"):
            pass
        elif kind == "Fence":
            self.put("fence seq_cst")
        elif kind in ("FunnelShl", "FunnelShr"):
            _, k, a = self.integer(ops[0])
            _, _, b = self.integer(ops[1])
            _, width, n = self.integer(ops[2])
            n = self.extend(n, width, k, False)
            stem = f"llvm.fsh{'l' if kind == 'FunnelShl' else 'r'}.{k}"
            self.number(to, into, self.intrinsic(k, stem, (k, a), (k, b), (k, n)), k)
        elif kind == "Wide":
            self.wide(to, into, words[0], ops)
        elif kind in ("AtomicLoad", "AtomicStore", "Swap", "CompareExchange", "Fetch"):
            self.atomic(to, into, kind, words, ops)
        elif kind == "SystemCall":
            self.system_call(to, into, words[0], ops)
        elif kind == "Wait":
            pointer, expected = self.pointer(ops[0]), self.integer(ops[1])[2]
            time = self.word(ops[2]) if len(ops) > 2 else "-1"
            self.put(f"call void @rt_wait(ptr {pointer}, i32 {expected}, i64 {time})")
        elif kind == "Wake":
            pointer = self.pointer(ops[0])
            many = self.integer(ops[1])[2] if len(ops) > 1 else "-1"
            self.put(f"call void @rt_wake(ptr {pointer}, i32 {many})")
        elif kind == "Spawn":
            entry, argument, size = self.pointer(ops[0]), self.pointer(ops[1]), self.word(ops[2])
            self.store("i8", self.value(f"call i8 @rt_spawn(ptr {entry}, ptr {argument}, i64 {size})"), to)
        elif kind == "MapPages":
            self.store("ptr", self.value(f"call ptr @rt_map(i64 {self.word(ops[0])})"), to)
        elif kind == "UnmapPages":
            pointer, size = self.pointer(ops[0]), self.word(ops[1])
            self.put(f"call void @rt_unmap(ptr {pointer}, i64 {size})")
        elif kind == "RemapPages":
            pointer, size, new = self.pointer(ops[0]), self.word(ops[1]), self.word(ops[2])
            self.store("ptr", self.value(f"call ptr @rt_remap(ptr {pointer}, i64 {size}, i64 {new})"), to)
        else:
            self.refuse(f"intrinsic: {kind}")

    def system_call(self, to, into, call, operands):
        # Operands past the sixth are lengths for the call's contract, which the kernel never sees.
        values = [self.word(o) for o in operands][:6]
        values += ["0"] * (6 - len(values))
        if call == "report":
            # core's own call: a panic's message goes to standard error.
            number, form, values = 64, 0, ["2", values[0], values[1], "0", "0", "0"]
        elif call in self.module.builder.syscalls:
            number, form = self.module.builder.syscalls[call]
        else:
            self.refuse(f"syscall: {call} is not in arm64's table")
        if form not in FORMS:
            self.refuse(f"syscall: {call} needs the {FORM_NAMES[form]} translation")
        given = ", ".join(f"i64 {v}" for v in [FORMS[form], number, *values])
        self.number(to, into, self.value(f"call i64 @rt_call({given})"))

    def repeat(self, to, source, stride, count):
        if not stride or not count:
            return
        head, body, done = self.new("repeat"), self.new("one"), self.new("repeated")
        counter = self.alloca(8, 8)
        self.store("i64", "0", counter)
        self.end(f"br label {head}")
        self.label(head)
        index = self.load("i64", counter)
        more = self.value(f"icmp ult i64 {index}, {count}")
        self.end(f"br i1 {more}, label {body}, label {done}")
        self.label(body)
        offset = self.value(f"mul i64 {index}, {stride}")
        self.copy(self.value(f"getelementptr i8, ptr {to}, i64 {offset}"), source, stride)
        self.store("i64", self.value(f"add i64 {index}, 1"), counter)
        self.end(f"br label {head}")
        self.label(done)

    def wide(self, to, into, op, ops):
        ty, kind, a = self.integer(ops[0])
        _, _, b = self.integer(ops[1])
        bits, signed = int(kind[1:]), is_signed(ty)
        first, _ = self.world.offset(into, 0, 0)
        second, other = self.world.offset(into, 0, 1)
        if op.startswith("Overflowing"):
            stem = f"llvm.{'s' if signed else 'u'}{op[11:].lower()}.with.overflow.{kind}"
            pair = self.intrinsic(f"{{{kind}, i1}}", stem, (kind, a), (kind, b))
            self.store(kind, self.value(f"extractvalue {{{kind}, i1}} {pair}, 0"), self.at(to, first))
            self.boolean(self.at(to, second), self.value(f"extractvalue {{{kind}, i1}} {pair}, 1"))
        elif op == "WideningMul":
            wide = f"i{2 * bits}"
            x = self.extend(a, kind, wide, signed)
            y = self.extend(b, kind, wide, signed)
            product = self.value(f"mul {wide} {x}, {y}")
            # The third and fourth operands are added to the product, which can't overflow it.
            for more in ops[2:]:
                z = self.extend(self.integer(more)[2], kind, wide, signed)
                product = self.value(f"add {wide} {product}, {z}")
            self.store(kind, self.value(f"trunc {wide} {product} to {kind}"), self.at(to, first))
            high = self.value(f"lshr {wide} {product}, {bits}")
            self.store(kind, self.value(f"trunc {wide} {high} to {kind}"), self.at(to, second))
        else:
            self.refuse(f"intrinsic: {op}")

    def atomic(self, to, into, kind, words, ops):
        acquire, release, both = ORDERS[words[-2]]
        ty = self.context.ty(words[-1])
        size = self.layout(ty).size
        if size not in (1, 2, 4, 8, 16):
            self.refuse(f"intrinsic: an atomic of {size} bytes")
        k = f"i{8 * size}"
        pointer = self.pointer(ops[0])
        values = [self.integer(o)[2] for o in ops[1:]]
        if kind == "AtomicLoad":
            self.store(k, self.value(f"load atomic {k}, ptr {pointer} {acquire}, align {size}"), to)
        elif kind == "AtomicStore":
            self.put(f"store atomic {k} {values[0]}, ptr {pointer} {release}, align {size}")
        elif kind == "CompareExchange":
            failure = "acquire" if both == "acq_rel" else "seq_cst"
            pair = self.value(f"cmpxchg ptr {pointer}, {k} {values[0]}, {k} {values[1]} {both} {failure}")
            self.store(k, self.value(f"extractvalue {{{k}, i1}} {pair}, 0"), to)
        else:
            if kind == "Swap":
                op = "xchg"
            else:
                name = name_of(words[0])
                if name in ("Min", "Max"):
                    op = name.lower() if is_signed(ty) else "u" + name.lower()
                else:
                    op = RMW[name]
            self.store(k, self.value(f"atomicrmw {op} ptr {pointer}, {k} {values[0]} {both}"), to)

    # Vectors.

    def count_of(self, operand):
        """The number of lanes of a vector operand, and its address and lane type."""
        address, ty = self.operand(operand)
        if ty[0] != "fs":
            self.refuse(f"vector: a {ty[0]} where a vector is")
        return address, ty[1], ty[2]

    def lane_value(self, address, ty, index):
        return self.at(address, index * self.layout(ty).stride)

    def active(self, mask, index):
        kind, words = mask
        if kind == "TrueLanes":
            address, ty, _ = self.count_of(words[0])
            return self.value(f"trunc i8 {self.load('i8', self.lane_value(address, ty, index))} to i1")
        if kind == "TopBits":
            address, ty, _ = self.count_of(words[0])
            k = f"i{8 * self.layout(ty).size}"
            return self.value(f"icmp slt {k} {self.load(k, self.lane_value(address, ty, index))}, 0")
        value = self.word(words[0])
        if kind == "SetBits":
            shifted = self.value(f"lshr i64 {value}, {index}")
            return self.value(f"trunc i64 {shifted} to i1")
        return self.value(f"icmp ugt i64 {value}, {index}")

    def picked(self, to, address, ty, count, index, fallback):
        """Copies lane `index` (an i64 value) of a vector to `to`, or `fallback` if out of range."""
        size, stride = self.layout(ty).size, self.layout(ty).stride
        inside = self.value(f"icmp ult i64 {index}, {count}")
        safe = self.value(f"select i1 {inside}, i64 {index}, i64 0")
        offset = self.value(f"mul i64 {safe}, {stride}")
        source = self.value(f"getelementptr i8, ptr {address}, i64 {offset}")
        self.copy(to, self.value(f"select i1 {inside}, ptr {source}, ptr {fallback}"), size)

    def vector(self, index, op):
        to, into = self.local(index)
        kind = name_of(op)
        words = op[1] if isinstance(op, tuple) else []
        if kind in ("FromArray", "ToArray", "Reinterpret"):
            source, ty = self.operand(words[0])
            self.copy(to, source, min(self.layout(ty).size, self.layout(into).size))
        elif kind == "ToBitmask":
            address, ty, count = self.count_of(words[0])
            total = "0"
            for lane in range(count):
                k = f"i{8 * self.layout(ty).size}"
                value = self.load(k, self.lane_value(address, ty, lane))
                top = "icmp ne" if ty == BOOL else "icmp slt"
                bit = self.value(f"zext i1 {self.value(f'{top} {k} {value}, 0')} to i64")
                total = self.value(f"or i64 {total}, {self.value(f'shl i64 {bit}, {lane}')}")
            self.number(to, into, total)
        elif kind == "GetLane":
            address, ty, count = self.count_of(words[0])
            zero = self.zeros(ty)
            self.picked(to, address, ty, count, self.word(words[1]), zero)
        elif kind == "Fold":
            operator, start, source = words
            address, ty, count = self.count_of(source)
            first, _ = self.operand(start)
            self.copy(to, first, self.layout(ty).size)
            for lane in range(count):
                self.fold(to, operator, ty, self.lane_value(address, ty, lane))
        elif kind in ("MaskedStore", "Scatter"):
            mask, pointer, source = words
            address, ty, count = self.count_of(source)
            size = self.layout(ty).size
            for lane in range(count):
                yes, done = self.new("lane"), self.new("kept")
                self.end(f"br i1 {self.active(mask, lane)}, label {yes}, label {done}")
                self.label(yes)
                self.copy(self.target(kind, pointer, ty, lane), self.lane_value(address, ty, lane), size)
                self.end(f"br label {done}")
                self.label(done)
        elif kind in ("Sha256Rounds", "Sha256Schedule"):
            self.refuse(f"vector: {kind}")
        else:
            if into[0] != "fs":
                self.refuse(f"vector: {kind} into a {into[0]}")
            ty, count = into[1], into[2]
            stride = self.layout(ty).stride
            made = self.alloca(self.layout(into).size, self.layout(into).align)
            for lane in range(count):
                self.build_lane(self.at(made, lane * stride), ty, lane, kind, words)
            self.copy(to, made, self.layout(into).size)

    def zeros(self, ty):
        layout = self.layout(ty)
        address = self.alloca(layout.size, layout.align)
        self.put(f"call void @llvm.memset.p0.i64(ptr {address}, i8 0, i64 {layout.size}, i1 false)")
        return address

    def fold(self, total, op, ty, source):
        size = self.layout(ty).size
        k = f"i{8 * size}"
        if is_float(ty):
            word = "float" if size == 4 else "double"
            a = self.value(f"bitcast {k} {self.load(k, total)} to {word}")
            b = self.value(f"bitcast {k} {self.load(k, source)} to {word}")
            name = name_of(op)
            if name in FBINARY:
                found = self.value(f"{FBINARY[name]} {word} {a}, {b}")
            elif name in FCALL:
                suffix = "f32" if word == "float" else "f64"
                found = self.intrinsic(word, f"llvm.{FCALL[name]}.{suffix}", (word, a), (word, b))
            else:
                self.refuse(f"binary: {name} of floats")
            self.floated(total, found, word)
        else:
            value, made = self.arithmetic(op, ty, self.load(k, total), self.load(k, source), k)
            self.store(k, self.extend(value, made, k, False), total)

    def target(self, kind, pointer, ty, lane):
        """The address that a masked or scattered access uses for a lane."""
        if kind in ("MaskedLoad", "MaskedStore"):
            return self.at(self.pointer(pointer), lane * self.layout(ty).stride)
        address, inner, _ = self.count_of(pointer)
        return self.load("ptr", self.lane_value(address, inner, lane))

    def build_lane(self, to, ty, lane, kind, words):
        size = self.layout(ty).size
        if kind in ("EachLane", "AllOnesIf"):
            self.lane = lane
            try:
                rvalue = words[0]
                target = ty
                if kind == "AllOnesIf":
                    target, out = BOOL, self.alloca(1, 1)
                else:
                    out = to
                if name_of(rvalue) == "Intrinsic":
                    self.intrinsic_value(out, target, *rvalue[1])
                else:
                    self.rvalue(out, target, rvalue)
            finally:
                self.lane = None
            if kind == "AllOnesIf":
                bit = self.value(f"trunc i8 {self.load('i8', out)} to i1")
                self.store(f"i{8 * size}", self.value(f"sext i1 {bit} to i{8 * size}"), to)
        elif kind == "LaneIndices":
            self.store(f"i{8 * size}", str(lane), to)
        elif kind == "Select":
            mask, yes, no = words
            first = self.lanes_of(yes, lane)
            second = self.lanes_of(no, lane)
            self.copy(to, self.value(f"select i1 {self.active(mask, lane)}, ptr {first}, ptr {second}"), size)
        elif kind == "SetLane":
            source, position, new = words
            index = self.word(position)
            same = self.value(f"icmp eq i64 {index}, {lane}")
            first = self.operand(new)[0]
            second = self.lanes_of(source, lane)
            self.copy(to, self.value(f"select i1 {same}, ptr {first}, ptr {second}"), size)
        elif kind == "Shuffle":
            first, second, indices = words
            index = indices[lane]
            source, _, count = self.count_of(first)
            if index >= count:
                source, index = self.count_of(second)[0], index - count
            self.copy(to, self.lane_value(source, ty, index), size)
        elif kind == "ShuffleBy":
            first, second, indices = words
            index = self.word(self.lane_operand(indices, lane))
            a, _, count = self.count_of(first)
            b = self.count_of(second)[0]
            upper = self.value(f"sub i64 {index}, {count}")
            zero = self.zeros(ty)
            rest = self.alloca(size, size)
            self.picked(rest, b, ty, count, upper, zero)
            self.picked(to, a, ty, count, index, rest)
        elif kind == "Swizzle":
            block_, table, indices = words
            address, _, count = self.count_of(table)
            index = self.word(self.lane_operand(indices, lane))
            zero = self.zeros(ty)
            if block_ == "None":
                self.picked(to, address, ty, count, index, zero)
            else:
                width = block_[1][0]
                start = lane - lane % width
                self.picked(to, self.lane_value(address, ty, start), ty, width, index, zero)
        elif kind == "ToBools":
            self.boolean(to, self.active(words[0], lane))
        elif kind in ("MaskedLoad", "Gather"):
            mask, pointer, fallback = words
            chosen = self.alloca(8, 8)
            self.store("ptr", self.lanes_of(fallback, lane), chosen)
            yes, done = self.new("lane"), self.new("kept")
            self.end(f"br i1 {self.active(mask, lane)}, label {yes}, label {done}")
            self.label(yes)
            self.store("ptr", self.target(kind, pointer, ty, lane), chosen)
            self.end(f"br label {done}")
            self.label(done)
            self.copy(to, self.load("ptr", chosen), size)
        else:
            self.refuse(f"vector: {kind}")

    def lane_operand(self, operand, lane):
        """An operand that stands for lane `lane` of a vector, as a new operand."""
        address, ty = self.operand(operand)
        if ty[0] != "fs":
            return operand
        index = -1 - len(self.used)
        self.used[index] = (self.lane_value(address, ty[1], lane), ty[1])
        return ("Copy", [index])

    def lanes_of(self, operand, lane):
        address, ty = self.operand(operand)
        return self.lane_value(address, ty[1], lane) if ty[0] == "fs" else address

    # Statements.

    def bulk(self, index, op, operands):
        to, into = self.local(index)
        first = self.pointer(operands[0])
        size = self.word(operands[2])
        if op == "FillBytes":
            byte = self.integer(operands[1])
            value = self.extend(byte[2], byte[1], "i8", False)
            self.put(f"call void @llvm.memset.p0.i64(ptr {first}, i8 {value}, i64 {size}, i1 false)")
            return
        second = self.pointer(operands[1])
        if op == "CompareBytes":
            found = self.value(f"call i32 @memcmp(ptr {first}, ptr {second}, i64 {size})")
            stem = "llvm.scmp.i8.i32"
            self.store("i8", self.intrinsic("i8", stem, ("i32", found), ("i32", "0")), to)
            return
        name = "memcpy" if op == "CopyNonoverlapping" else "memmove"
        self.put(f"call void @llvm.{name}.p0.p0.i64(ptr {first}, ptr {second}, i64 {size}, i1 false)")

    def read_constant(self, index, argument, number):
        to, into = self.local(index)
        size = self.layout(into).size
        kind, words = argument
        if kind == "Known":
            item, context = self.world.impl(self.context.term(words[0]))
            source = self.module.impl_constant(context, parse(item.constants[number]))
        else:
            table = self.witness(argument)
            listed = self.load("ptr", self.value(f"getelementptr ptr, ptr {table}, i64 1"))
            source = self.load("ptr", self.value(f"getelementptr ptr, ptr {listed}, i64 {number}"))
        self.copy(to, source, size)

    def call(self, index, function, operands):
        arguments = [self.local(index)[0], *(self.operand(o)[0] for o in operands)]
        callee = self.callee(function)
        self.put(f"call void {callee}({', '.join(f'ptr {a}' for a in arguments)})")

    def flat(self, line):
        statement = parse(line)
        kind, words = statement if isinstance(statement, tuple) else (statement, [])
        if kind == "Assign":
            self.assign(*words)
        elif kind == "Store":
            address, ty = self.place(words[0])
            source, given = self.operand(words[1])
            self.same(address, source, ty, given)
        elif kind == "Call":
            self.call(*words)
        elif kind == "Vector":
            self.vector(*words)
        elif kind == "Bulk":
            self.bulk(*words)
        elif kind == "ReadConstant":
            self.read_constant(words[0], words[1], words[3])
        elif kind == "Return":
            address, ty = self.operand(words[0])
            self.same("%ret", address, self.context.ty(parse(self.item.result)), ty)
            self.end("ret void")
        elif kind == "Exit":
            self.end(f"br label {self.targets[-1 - words[0]]}")
        elif kind == "Abort":
            self.put(f"call void @rt_abort(i32 {ABORTS.index(words[0])})")
            self.end("unreachable")
        elif kind == "Unreachable":
            self.put("call void @rt_abort(i32 99)")
            self.end("unreachable")
        else:
            self.refuse(f"statement: {kind}")

    def statements(self, body):
        for statement in body:
            kind = statement[0]
            if kind == "plain":
                self.flat(statement[1])
            elif kind == "block":
                done = self.new("done")
                self.targets.append(done)
                self.statements(statement[2])
                self.targets.pop()
                if not self.dead:
                    self.end(f"br label {done}")
                self.label(done)
            elif kind == "loop":
                head, after = self.new("loop"), self.new("after")
                self.end(f"br label {head}")
                self.label(head)
                self.targets.append(head)
                self.statements(statement[2])
                self.targets.pop()
                if not self.dead:
                    self.end(f"br label {head}")
                # Only a `block` around the loop leaves it.
                self.label(after)
                self.end("unreachable")
            elif kind == "storage":
                index, _, ty = statement[1].partition(" ")
                layout = self.layout(self.context.ty(parse(ty)))
                self.store("ptr", self.alloca(layout.size, layout.align), self.local(int(index))[0])
                self.statements(statement[2])
            elif kind == "cond":
                _, k, value = self.integer(parse(statement[1]))
                bit = self.value(f"trunc {k} {value} to i1")
                yes, no, join = (self.new(s) for s in ("yes", "no", "join"))
                self.end(f"br i1 {bit}, label {yes}, label {no}")
                for label, inner in ((yes, statement[2]), (no, statement[3])):
                    self.label(label)
                    self.statements(inner)
                    if not self.dead:
                        self.end(f"br label {join}")
                self.label(join)
            elif kind == "switch":
                _, size, value = self.integer(parse(statement[1]))
                labels = [self.new("arm") for _ in statement[2]]
                last, join = self.new("last"), self.new("join")
                cases = " ".join(f"{size} {key}, label {label}"
                                 for label, (keys, _) in zip(labels, statement[2]) for key in parse(keys))
                self.end(f"switch {size} {value}, label {last} [ {cases} ]")
                for label, inner in [*zip(labels, (b for _, b in statement[2])), (last, statement[3])]:
                    self.label(label)
                    self.statements(inner)
                    if not self.dead:
                        self.end(f"br label {join}")
                self.label(join)
            else:
                self.refuse(f"statement: {kind}")

    def emit(self):
        if self.item.entry != "Start":
            self.refuse("statement: a coroutine's resume entry")
        given = [f"ptr %a{i}" for i in range(self.parameters)]
        for index in range(self.parameters):
            address, ty = self.local(index)
            self.copy(address, f"%a{index}", self.layout(ty).size)
        body, end = block(self.item.body)
        if end != len(self.item.body):
            self.refuse("statement: can't read the body")
        self.statements(body)
        if not self.dead:
            self.end("unreachable")
        head = f"define void {self.symbol}({', '.join(['ptr %ret', *given])}) {{"
        return "\n".join([head, "entry:", *self.allocas, *self.lines, "}"])
