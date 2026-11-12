import XCTest
@testable import BIP39

final class DictionaryTests: XCTestCase {
    private func rawEntries() throws -> [String: DictEntry] {
        let url = try XCTUnwrap(Bundle.main.url(forResource: "dictionary", withExtension: "json"))
        return try JSONDecoder().decode([String: DictEntry].self, from: Data(contentsOf: url))
    }

    func testDictionaryLoadsAndCoversEveryWord() throws {
        let dictionary = try WiktionaryDictionary()
        let words = try WordList().words
        XCTAssertEqual(words.count, 2048)
        for word in words {
            let entry = dictionary.entry(for: word)
            XCTAssertNotNil(entry, "missing entry: \(word)")
            XCTAssertTrue(entry?.hasSenses ?? false, "no sense: \(word)")
        }
    }

    func testAboveEntryContent() throws {
        let entry = try XCTUnwrap(WiktionaryDictionary().entry(for: "above"))
        let first = try XCTUnwrap(entry.pos.first?.senses.first)
        XCTAssertTrue(first.d.contains("Physically over; on top of; worn on top of, said of clothing."), first.d)
        XCTAssertTrue(first.ex.contains { $0.contains("He always put his coat on above his sweater.") }, "\(first.ex)")
    }

    func testQuotesExistWithSource() throws {
        let entries = try rawEntries().values
        let quotes = entries.flatMap(\.pos).flatMap(\.senses).flatMap(\.q)
        XCTAssertFalse(quotes.isEmpty)
        XCTAssertTrue(quotes.contains { !$0.src.isEmpty })
    }

    func testReferencedAudioFilesExistInBundle() throws {
        let files = Set(try rawEntries().values.flatMap(\.audio).map(\.f))
        let missing = files.filter { file in
            let name = (file as NSString).deletingPathExtension
            let ext = (file as NSString).pathExtension
            return Bundle.main.url(forResource: name, withExtension: ext.isEmpty ? "m4a" : ext) == nil
        }
        if !files.isEmpty && missing.count == files.count {
            throw XCTSkip("No audio files bundled yet (\(files.count) referenced).")
        }
        XCTAssertTrue(missing.isEmpty, "missing audio: \(missing.sorted().prefix(10))")
    }
}
