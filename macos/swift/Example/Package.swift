// swift-tools-version: 6.0
// SPDX-License-Identifier: Apache-2.0
import PackageDescription

let package = Package(
    name: "ByteCounter",
    platforms: [.macOS("26.0")],
    dependencies: [.package(name: "RattleSwift", path: "..")],
    targets: [
        .target(name: "Counters", plugins: [.plugin(name: "RattleUnproved", package: "RattleSwift")]),
        .testTarget(name: "CounterTests", dependencies: ["Counters"]),
    ]
)
