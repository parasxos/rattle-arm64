// SPDX-License-Identifier: Apache-2.0
import Foundation
import PackagePlugin

@main
struct CheckGuest: BuildToolPlugin {
    func createBuildCommands(context: PluginContext, target: Target) throws -> [Command] {
        let guest = context.package.directoryURL.appending(path: "Guest/score.rt")
        let script = URL(fileURLWithPath: #filePath).deletingLastPathComponent().appending(path: "check.py")
        let driver = URL(fileURLWithPath: ProcessInfo.processInfo.environment["RATTLE_MAC"]
                         ?? "/opt/homebrew/bin/rattle-mac")
        let output = context.pluginWorkDirectoryURL.appending(path: "score.guest")
        return [.buildCommand(
            displayName: "Check the Rattle high score contract",
            executable: URL(fileURLWithPath: "/usr/bin/python3"),
            arguments: ["-IB", script.path, driver.path, guest.path, output.path],
            inputFiles: [guest, driver, script], outputFiles: [output]
        )]
    }
}
