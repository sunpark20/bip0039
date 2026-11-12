import ReportKit
import SwiftUI
import UIKit

struct SettingsView: View {
    let onClose: () -> Void
    @State private var reportMessage: String?

    private var metadata: ReportMetadata { .current() }

    var body: some View {
        NavigationStack {
            List {
                Section {
                    LabeledContent("App", value: "BIP39")
                    LabeledContent("Version", value: "\(metadata.version) (\(metadata.build))")
                }

                Section("Report a bug") {
                    Button(action: openReport) {
                        Label("Report on GitHub", systemImage: "ladybug")
                    }
                    .accessibilityIdentifier("reportBug")
                    Text("Opens a public GitHub issue form in Safari (only when you tap) with only app version, OS and generic device type filled in. Do not post recovery words or personal data.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    if let reportMessage {
                        Text(reportMessage).font(.footnote).foregroundStyle(.secondary)
                    }
                }

                Section("Open Source & Licenses") {
                    notice("BIP-39 English word list", file: "WordList-LICENSE", id: "license_wordlist")
                    notice("English Wiktionary", file: "Dictionary-LICENSE", id: "license_wiktionary")
                    NavigationLink("Pronunciation audio credits") { AudioCreditsView() }
                        .accessibilityIdentifier("license_audio")
                    notice("ReportKit", id: "license_reportkit",
                           text: "ReportKit\nhttps://github.com/sunpark20/errorreport\n\nA small helper by the app author that builds the public GitHub issue-form link used by the bug report button. It sends nothing by itself; the link is opened in Safari only when you tap the button.")
                    notice("BIP39 app (MIT)", file: "App-LICENSE", id: "license_app")
                }
            }
            .navigationTitle("Settings")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button(action: onClose) { Image(systemName: "xmark") }
                        .accessibilityLabel("Close")
                        .accessibilityIdentifier("closeSettings")
                }
            }
            .scrollContentBackground(.hidden)
            .background(.white)
        }
        .foregroundStyle(.black)
        .tint(.black)
        .preferredColorScheme(.light)
    }

    private func notice(_ title: String, file: String, id: String) -> some View {
        NavigationLink(title) { NoticeView(title: title, text: Self.bundledText(file)) }
            .accessibilityIdentifier(id)
    }

    private func notice(_ title: String, id: String, text: String) -> some View {
        NavigationLink(title) { NoticeView(title: title, text: text) }
            .accessibilityIdentifier(id)
    }

    static func bundledText(_ name: String) -> String {
        guard let url = Bundle.main.url(forResource: name, withExtension: "txt"),
              let text = try? String(contentsOf: url, encoding: .utf8) else { return "Notice unavailable." }
        return text
    }

    /// Opens the public issue form in Safari. Never falls back to the pasteboard:
    /// the app leaves no copy of anything behind.
    private func openReport() {
        guard let link = ReportTargets.bip0039.github(metadata: metadata),
              UIApplication.shared.canOpenURL(link.url) else {
            reportMessage = "The report link could not be opened."
            return
        }
        reportMessage = nil
        UIApplication.shared.open(link.url)
    }
}

private struct NoticeView: View {
    let title: String
    let text: String

    var body: some View {
        ScrollView {
            Text(text)
                .font(.footnote)
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(16)
        }
        .background(.white)
        .navigationTitle(title)
        .navigationBarTitleDisplayMode(.inline)
    }
}

private struct AudioCredit: Decodable, Identifiable {
    let key: String
    let file: String
    let artist: String
    let license: String
    let url: String
    var id: String { key }
}

private struct AudioCreditsView: View {
    @State private var credits: [AudioCredit]?

    var body: some View {
        Group {
            if let credits {
                if credits.isEmpty {
                    Text("No audio credits.").foregroundStyle(.secondary)
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                } else {
                    ScrollView {
                        LazyVStack(alignment: .leading, spacing: 12) {
                            Text("Recordings from Wikimedia Commons, each under its author's license.")
                                .font(.footnote).foregroundStyle(.secondary)
                            ForEach(credits) { c in
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(c.file).font(.footnote.weight(.semibold))
                                    Text("\(c.artist.isEmpty ? "Unknown" : c.artist) — \(c.license.isEmpty ? "unknown license" : c.license)")
                                        .font(.caption).foregroundStyle(.secondary)
                                    if !c.url.isEmpty {
                                        Text(c.url).font(.caption2).foregroundStyle(.secondary)
                                    }
                                }
                            }
                        }
                        .padding(16)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
            } else {
                ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .background(.white)
        .navigationTitle("Audio credits")
        .navigationBarTitleDisplayMode(.inline)
        .task {
            credits = await Task.detached(priority: .userInitiated) { Self.load() }.value
        }
    }

    private nonisolated static func load() -> [AudioCredit] {
        struct Raw: Decodable {
            let file: String?, artist: String?, license: String?, url: String?
        }
        guard let url = Bundle.main.url(forResource: "Audio-CREDITS", withExtension: "json"),
              let data = try? Data(contentsOf: url),
              let raw = try? JSONDecoder().decode([String: Raw].self, from: data) else { return [] }
        return raw.map { k, v in
            AudioCredit(key: k, file: v.file ?? k, artist: v.artist ?? "", license: v.license ?? "", url: v.url ?? "")
        }.sorted { $0.key < $1.key }
    }
}
