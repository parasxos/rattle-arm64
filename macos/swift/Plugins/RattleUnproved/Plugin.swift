// SPDX-License-Identifier: Apache-2.0
import Foundation
import PackagePlugin

@main
struct RattleUnproved: BuildToolPlugin {
    func createBuildCommands(context: PluginContext, target: Target) throws -> [Command] {
        let guest = context.package.directoryURL.appending(path: "Guest")
        let out = context.pluginWorkDirectoryURL
        let tool = URL(fileURLWithPath: #filePath).deletingLastPathComponent().appending(path: "generate.py")
        let driver = URL(fileURLWithPath: ProcessInfo.processInfo.environment["RATTLE_MAC"]
                         ?? "/opt/homebrew/bin/rattle-mac")
        let inputs = try FileManager.default.contentsOfDirectory(
            at: guest, includingPropertiesForKeys: nil
        ).sorted { $0.path < $1.path }
        return [.buildCommand(
            displayName: "Build Rattle library for \(target.name) (unproved)",
            executable: URL(fileURLWithPath: "/usr/bin/python3"),
            arguments: ["-IB", tool.path, driver.path, guest.path, out.path],
            inputFiles: [tool, driver] + inputs,
            outputFiles: [out.appending(path: "Guest.swift"), out.appending(path: "libguest.dylib")]
        )]
    }
}
