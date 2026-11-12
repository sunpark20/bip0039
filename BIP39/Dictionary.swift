import Foundation

struct DictIPA: Decodable, Hashable, Sendable {
    let a: String
    let v: String
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        a = try c.decodeIfPresent(String.self, forKey: .a) ?? ""
        v = try c.decodeIfPresent(String.self, forKey: .v) ?? ""
    }
    private enum CodingKeys: String, CodingKey { case a, v }
}

struct DictAudio: Decodable, Hashable, Sendable {
    let a: String
    let f: String
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        a = try c.decodeIfPresent(String.self, forKey: .a) ?? ""
        f = try c.decodeIfPresent(String.self, forKey: .f) ?? ""
    }
    private enum CodingKeys: String, CodingKey { case a, f }
}

struct DictQuote: Decodable, Hashable, Sendable {
    let t: String
    let src: String
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        t = try c.decodeIfPresent(String.self, forKey: .t) ?? ""
        src = try c.decodeIfPresent(String.self, forKey: .src) ?? ""
    }
    private enum CodingKeys: String, CodingKey { case t, src }
}

struct DictSense: Decodable, Hashable, Sendable {
    let d: String
    let ex: [String]
    let q: [DictQuote]
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        d = try c.decodeIfPresent(String.self, forKey: .d) ?? ""
        ex = try c.decodeIfPresent([String].self, forKey: .ex) ?? []
        q = try c.decodeIfPresent([DictQuote].self, forKey: .q) ?? []
    }
    private enum CodingKeys: String, CodingKey { case d, ex, q }
}

struct DictPOS: Decodable, Hashable, Sendable {
    let name: String
    let senses: [DictSense]
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        name = try c.decodeIfPresent(String.self, forKey: .name) ?? ""
        senses = try c.decodeIfPresent([DictSense].self, forKey: .senses) ?? []
    }
    private enum CodingKeys: String, CodingKey { case name, senses }
}

struct DictEntry: Decodable, Hashable, Sendable {
    let ipa: [DictIPA]
    let audio: [DictAudio]
    let pos: [DictPOS]
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        ipa = try c.decodeIfPresent([DictIPA].self, forKey: .ipa) ?? []
        audio = try c.decodeIfPresent([DictAudio].self, forKey: .audio) ?? []
        pos = try c.decodeIfPresent([DictPOS].self, forKey: .pos) ?? []
    }
    private enum CodingKeys: String, CodingKey { case ipa, audio, pos }

    var hasSenses: Bool { pos.contains { !$0.senses.isEmpty } }
}

/// Offline Wiktionary data bundled with the app. Named to avoid clashing with Swift.Dictionary.
struct WiktionaryDictionary: Sendable {
    private let entries: [String: DictEntry]

    init(bundle: Bundle = .main) throws {
        guard let url = bundle.url(forResource: "dictionary", withExtension: "json") else {
            throw CocoaError(.fileNoSuchFile)
        }
        let data = try Data(contentsOf: url, options: .mappedIfSafe)
        entries = try JSONDecoder().decode([String: DictEntry].self, from: data)
    }

    func entry(for word: String) -> DictEntry? { entries[word] }
}
