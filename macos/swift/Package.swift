// swift-tools-version: 6.0
// SPDX-License-Identifier: Apache-2.0
import PackageDescription

let package = Package(
    name: "RattleSwift",
    platforms: [.macOS("26.0")],
    products: [.plugin(name: "RattleUnproved", targets: ["RattleUnproved"])],
    targets: [.plugin(name: "RattleUnproved", capability: .buildTool())]
)
