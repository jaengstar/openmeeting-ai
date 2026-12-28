import Foundation
import AVFoundation
let engine = AVSpeechSynthesizer()
let utterance = AVSpeechUtterance(string: CommandLine.arguments[1])
utterance.voice = AVSpeechSynthesisVoice(language:"ko-KR")!
utterance.rate = 0.48
var started = false
engine.write(utterance) { buffer in
    guard let audio = buffer as? AVAudioPCMBuffer else { exit(2) }
    if audio.frameLength == 0 { exit(0) }
    if !started {
        started = true
        FileHandle.standardError.write(Data("\(audio.format.sampleRate)\n".utf8))
    }
    let bytes = Data(bytes: audio.floatChannelData![0], count: Int(audio.frameLength)*4)
    FileHandle.standardOutput.write(bytes)
}
RunLoop.main.run()
