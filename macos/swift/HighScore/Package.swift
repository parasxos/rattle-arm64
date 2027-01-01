// swift-tools-version: 6.0
// SPDX-License-Identifier: Apache-2.0
import PackageDescription

let package = Package(
    name: "HighScore",
    platforms: [.macOS("26.0")],
    targets: [
        .executableTarget(name: "HighScore", plugins: ["CheckGuest"]),
        .plugin(name: "CheckGuest", capability: .buildTool()),
    ]
)
