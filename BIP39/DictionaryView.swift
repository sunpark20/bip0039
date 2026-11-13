import SwiftUI

struct DictionaryView: View {
    let word: String
    let dictionary: WiktionaryDictionary?
    let loadFailed: Bool
    @ObservedObject var player: PronunciationPlayer
    let onClose: () -> Void

    var body: some View {
        ZStack(alignment: .topTrailing) {
            content
            Button(action: onClose) {
                Image(systemName: "xmark")
                    .font(.system(size: 17, weight: .semibold))
                    .frame(width: 44, height: 44)
                    .background(Color(white: 0.94), in: Circle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Close")
            .accessibilityIdentifier("closeDictionary")
            .padding(.top, 12)
            .padding(.trailing, 16)
        }
        .foregroundStyle(.black)
        .background(.white)
        .preferredColorScheme(.light)
        .onDisappear { player.stop() }
    }

    @ViewBuilder
    private var content: some View {
        if let dictionary {
            let entry = dictionary.entry(for: word)
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 14) {
                    header(entry)
                    if let entry, entry.hasSenses {
                        ForEach(Array(entry.pos.enumerated()), id: \.offset) { p, pos in
                            if !pos.senses.isEmpty { posSection(pos, index: p) }
                        }
                    } else {
                        Text("No entry")
                            .foregroundStyle(.secondary)
                            .accessibilityIdentifier("noEntry")
                    }
                    Text("Source: Wiktionary (CC BY-SA 4.0). Audio: Wikimedia Commons.")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .padding(.top, 12)
                }
                .padding(.horizontal, 20)
                .padding(.top, 20)
                .padding(.bottom, 32)
                .frame(maxWidth: .infinity, alignment: .leading)
            }
        } else if loadFailed {
            Text("No entry")
                .foregroundStyle(.secondary)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
        } else {
            ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
        }
    }

    private func header(_ entry: DictEntry?) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .firstTextBaseline, spacing: 12) {
                Text(word)
                    .font(.largeTitle.weight(.bold))
                    .accessibilityAddTraits(.isHeader)
                    .accessibilityIdentifier("dictionaryWord")
                if let entry, !entry.ipa.isEmpty {
                    Text(entry.ipa.map(\.v).joined(separator: "  "))
                        .font(.body)
                        .foregroundStyle(Color(white: 0.3))
                        .accessibilityIdentifier("dictionaryIPA")
                }
            }
            .padding(.trailing, 56)
            if let entry, !entry.audio.isEmpty {
                FlowButtons(entry: entry, player: player)
            }
        }
    }

    private func posSection(_ pos: DictPOS, index p: Int) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(pos.name)
                .font(.title3.weight(.semibold))
                .italic()
                .padding(.top, 8)
                .accessibilityAddTraits(.isHeader)
            ForEach(Array(pos.senses.enumerated()), id: \.offset) { s, sense in
                HStack(alignment: .firstTextBaseline, spacing: 8) {
                    Text("\(s + 1).")
                        .font(.body.weight(.semibold))
                        .foregroundStyle(.secondary)
                        .frame(minWidth: 26, alignment: .trailing)
                    VStack(alignment: .leading, spacing: 8) {
                        Text(sense.d).font(.body)
                        ForEach(Array(sense.ex.enumerated()), id: \.offset) { _, ex in
                            Text(Self.emphasized(ex, word: word))
                                .italic()
                                .font(.callout)
                        }
                        ForEach(Array(sense.q.enumerated()), id: \.offset) { _, quote in
                            VStack(alignment: .leading, spacing: 2) {
                                Text(Self.emphasized(quote.t, word: word))
                                    .font(.footnote)
                                if !quote.src.isEmpty {
                                    Text(quote.src)
                                        .font(.caption)
                                        .foregroundStyle(.secondary)
                                }
                            }
                            .foregroundStyle(Color(white: 0.3))
                            .padding(.leading, 10)
                            .overlay(alignment: .leading) {
                                Rectangle().fill(Color(white: 0.85)).frame(width: 2)
                            }
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                .accessibilityElement(children: .contain)
                .accessibilityIdentifier("sense_\(p)_\(s)")
            }
        }
    }

    /// Bolds case-insensitive occurrences of the headword.
    static func emphasized(_ text: String, word: String) -> AttributedString {
        var result = AttributedString(text)
        guard !word.isEmpty else { return result }
        var searchStart = text.startIndex
        while let range = text.range(of: word, options: [.caseInsensitive, .diacriticInsensitive],
                                     range: searchStart..<text.endIndex) {
            if let lower = AttributedString.Index(range.lowerBound, within: result),
               let upper = AttributedString.Index(range.upperBound, within: result) {
                result[lower..<upper].inlinePresentationIntent = .stronglyEmphasized
            }
            searchStart = range.upperBound
        }
        return result
    }
}

/// One speaker icon followed by compact, wrapping chips (one per recording).
private struct FlowButtons: View {
    let entry: DictEntry
    @ObservedObject var player: PronunciationPlayer

    var body: some View {
        let clips = Array(entry.audio.enumerated())
        HStack(alignment: .top, spacing: 8) {
            Image(systemName: "speaker.wave.2.fill")
                .font(.subheadline)
                .foregroundStyle(.secondary)
                .frame(height: 36)
                .accessibilityHidden(true)
            WrapLayout(spacing: 6) {
                ForEach(clips, id: \.offset) { index, clip in
                    let playing = player.playingFile == clip.f
                    let title = (clip.a.isEmpty || clip.a == "Audio") ? "\(index + 1)" : clip.a
                    Button { player.play(clip) } label: {
                        Text(title)
                            .font(.subheadline.weight(.medium))
                            .foregroundStyle(playing ? Color.white : Color.black)
                            .padding(.horizontal, 12)
                            .frame(minWidth: 36, minHeight: 36)
                            .background(playing ? Color.black : Color(white: 0.94), in: Capsule())
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel("Play \(title)")
                    .accessibilityIdentifier("play_\(clip.f)")
                }
            }
        }
    }
}

/// Left-to-right layout that wraps to the next line when a row is full.
private struct WrapLayout: Layout {
    var spacing: CGFloat

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        arrange(width: proposal.width ?? .infinity, subviews: subviews).size
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        let result = arrange(width: bounds.width, subviews: subviews)
        for (subview, origin) in zip(subviews, result.origins) {
            subview.place(at: CGPoint(x: bounds.minX + origin.x, y: bounds.minY + origin.y),
                          proposal: .unspecified)
        }
    }

    private func arrange(width: CGFloat, subviews: Subviews) -> (size: CGSize, origins: [CGPoint]) {
        var origins: [CGPoint] = []
        var x: CGFloat = 0, y: CGFloat = 0, rowHeight: CGFloat = 0, maxX: CGFloat = 0
        for subview in subviews {
            let size = subview.sizeThatFits(.unspecified)
            if x > 0, x + size.width > width {
                x = 0
                y += rowHeight + spacing
                rowHeight = 0
            }
            origins.append(CGPoint(x: x, y: y))
            x += size.width + spacing
            rowHeight = max(rowHeight, size.height)
            maxX = max(maxX, x - spacing)
        }
        return (CGSize(width: maxX, height: y + rowHeight), origins)
    }
}
