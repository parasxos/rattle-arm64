// SPDX-License-Identifier: Apache-2.0
import Foundation
import SwiftUI

enum Score {
    static func best(_ previous: UInt32, _ round: UInt32) throws -> UInt32 {
        guard let helper = Bundle.module.url(forResource: "score", withExtension: "guest") else {
            throw CocoaError(.fileNoSuchFile)
        }
        let task = Process()
        let pipe = Pipe()
        task.executableURL = helper
        task.arguments = [String(previous), String(round)]
        task.standardOutput = pipe
        try task.run()
        let bytes = pipe.fileHandleForReading.readDataToEndOfFile()
        task.waitUntilExit()
        guard task.terminationReason == .exit, task.terminationStatus == 0,
              let value = UInt32(String(decoding: bytes, as: UTF8.self)
                .trimmingCharacters(in: .whitespacesAndNewlines)) else {
            throw CocoaError(.fileReadCorruptFile)
        }
        return value
    }
}

struct Scores: View {
    @State private var previous: UInt32 = 12
    @State private var round: UInt32 = 17
    @State private var result: UInt32?
    @State private var failure: String?

    private func update() {
        do {
            result = try Score.best(previous, round)
            failure = nil
        } catch {
            result = nil
            failure = error.localizedDescription
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            Label("High score", systemImage: "trophy.fill").font(.title2.bold())
            Text(result.map { String($0) } ?? "…")
                .font(.system(size: 72, weight: .semibold, design: .rounded))
                .monospacedDigit()
                .foregroundStyle(.tint)
                .contentTransition(.numericText())
            if let failure { Text(failure).foregroundStyle(.red) }
            Divider()
            Stepper("Previous best   \(previous)", value: $previous, in: 0...99)
            Stepper("This round   \(round)", value: $round, in: 0...99)
            Text("Rattle checked the maximum function at build time.")
                .font(.caption).foregroundStyle(.secondary)
        }
        .padding(28)
        .frame(width: 350)
        .onAppear(perform: update)
        .onChange(of: previous) { update() }
        .onChange(of: round) { update() }
    }
}

struct HighScoreApp: App {
    var body: some Scene {
        Window("High Score", id: "scores") { Scores() }
            .windowResizability(.contentSize)
    }
}

@main
struct Entry {
    @MainActor static func main() throws {
        if CommandLine.arguments.dropFirst().first == "--check" {
            for (a, b): (UInt32, UInt32) in [(12, 17), (8, 8), (.max, 0)] {
                let score = try Score.best(a, b)
                guard score == max(a, b) else { throw CocoaError(.validationMissingMandatoryProperty) }
                print("\(a) \(b) -> \(score)")
            }
        } else {
            HighScoreApp.main()
        }
    }
}
