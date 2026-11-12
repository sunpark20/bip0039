import AVFoundation
import SwiftUI

/// Plays bundled pronunciation clips. No network, no file writes.
@MainActor
final class PronunciationPlayer: NSObject, ObservableObject, AVAudioPlayerDelegate {
    @Published private(set) var playingFile: String?
    private var player: AVAudioPlayer?

    func play(_ clip: DictAudio) {
        let file = clip.f
        if playingFile == file { stop(); return }
        stop()
        let name = (file as NSString).deletingPathExtension
        guard let url = Bundle.main.url(forResource: name, withExtension: "m4a") else { return }
        do {
            try AVAudioSession.sharedInstance().setCategory(.playback, mode: .default)
            try AVAudioSession.sharedInstance().setActive(true)
            let p = try AVAudioPlayer(contentsOf: url)
            p.delegate = self
            guard p.play() else { return }
            player = p
            playingFile = file
        } catch {
            player = nil
            playingFile = nil
        }
    }

    func stop() {
        player?.stop()
        player = nil
        playingFile = nil
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
    }

    nonisolated func audioPlayerDidFinishPlaying(_ player: AVAudioPlayer, successfully flag: Bool) {
        Task { @MainActor in
            if self.player === player {
                self.stop()
            }
        }
    }
}
