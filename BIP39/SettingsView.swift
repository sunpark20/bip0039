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
                    Text("This app keeps no records of anything you do, such as tapping words or playing audio. Use only copies installed from the official App Store.")
                        .font(.subheadline.weight(.medium))
                        .accessibilityIdentifier("noRecordNotice")
                }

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

/// One line per recording author (all their files combined).
private struct AudioAuthor: Identifiable {
    let name: String
    let licenses: String
    let count: Int
    var id: String { name }
}

private struct AudioCreditsView: View {
    @State private var authors: [AudioAuthor]?

    var body: some View {
        Group {
            if let authors {
                if authors.isEmpty {
                    Text("No audio credits.").foregroundStyle(.secondary)
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                } else {
                    List {
                        Section {
                            ForEach(authors) { a in
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(a.name).font(.footnote.weight(.semibold)).lineLimit(2)
                                    Text("\(a.licenses) · \(a.count)")
                                        .font(.caption).foregroundStyle(.secondary)
                                }
                            }
                        } header: {
                            Text("Recordings from Wikimedia Commons, credited by author with each license. Per-file details are on Commons.")
                                .textCase(nil)
                        }
                    }
                    .listStyle(.plain)
                }
            } else {
                ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .background(.white)
        .navigationTitle("Audio credits")
        .navigationBarTitleDisplayMode(.inline)
        .task {
            authors = await Task.detached(priority: .userInitiated) { Self.load() }.value
        }
    }

    private nonisolated static func load() -> [AudioAuthor] {
        struct Raw: Decodable {
            let artist: String?, license: String?
        }
        guard let url = Bundle.main.url(forResource: "Audio-CREDITS", withExtension: "json"),
              let data = try? Data(contentsOf: url),
              let raw = try? JSONDecoder().decode([String: Raw].self, from: data) else { return [] }
        var byAuthor: [String: (licenses: Set<String>, count: Int)] = [:]
        for v in raw.values {
            let name = (v.artist ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            let key = name.isEmpty ? "Unknown" : name
            let lic = (v.license ?? "").isEmpty ? "unknown license" : v.license!
            var e = byAuthor[key] ?? ([], 0)
            e.licenses.insert(lic)
            e.count += 1
            byAuthor[key] = e
        }
        return byAuthor.map { AudioAuthor(name: $0.key, licenses: $0.value.licenses.sorted().joined(separator: ", "), count: $0.value.count) }
            .sorted { $0.count != $1.count ? $0.count > $1.count : $0.name < $1.name }
    }
}
