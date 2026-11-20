// home-m4-api OCR 도우미 (task-013) — 표준 입력의 이미지 1장을 Apple Vision 으로 읽어 JSON 한 개를 표준 출력에 낸다.
//
// 엔진 설정은 TheSecondBrain P0-3 실측(scripts/phase0/ocr-real-vision.swift)과 같다:
//   VNRecognizeTextRequest · accurate · ["ko-KR","en-US"] · 언어 교정 끔 · 언어 자동 감지 끔 · EXIF 방향 반영.
// 실측과 달라진 점(계약 §2): 파일 경로 대신 표준 입력 바이트, 이미지 1장, box 를 왼쪽 위 원점으로,
// 종료 코드 고정, 디코드 전 매직 바이트·픽셀 상한 검사.
//
// 종료 코드: 0 성공 · 10 디코드 실패 · 11 지원하지 않는 형식 · 12 픽셀 상한 초과 · 20 Vision 수행 오류
//           (그 외: 2 인자 오류 · 13 입력 상한 초과 · 21 자체 시험 불일치 · 30 내부 오류)
// 표준 오류에는 고정 코드 문자열 한 줄만 쓴다 — 인식 글자·경로·Vision 오류 메시지를 쓰지 않는다.
// 디스크에 아무것도 쓰지 않는다(입력·출력·자체 시험 이미지 모두 메모리).
//
// 사용:
//   ocr-helper [--max-bytes N] [--max-long-side N] [--max-pixels N] [--max-seconds N]  < image
//   ocr-helper --version
//   ocr-helper --self-test        (합성 글자를 그려 읽고 일치 여부·줄 수만 출력)
import CoreGraphics
import CoreText
import Darwin
import Foundation
import ImageIO
import Vision

let helperVersion = "1.0.0"

enum ExitCode: Int32 {
    case ok = 0
    case usage = 2
    case undecodable = 10
    case unsupported = 11
    case dimensions = 12
    case inputTooLarge = 13
    case vision = 20
    case selfTestMismatch = 21
    case internalError = 30
}

func fail(_ code: ExitCode, _ tag: String) -> Never {
    FileHandle.standardError.write(Data((tag + "\n").utf8))
    exit(code.rawValue)
}

struct Limits {
    var maxBytes = 20 * 1024 * 1024
    var maxLongSide = 12_000
    var maxPixels = 60_000_000
    var maxSeconds: UInt32 = 60
}

// ---------------------------------------------------------------- 인자

var limits = Limits()
var mode = "recognize"
do {
    var args = Array(CommandLine.arguments.dropFirst())
    func intValue(_ name: String) -> Int {
        guard !args.isEmpty, let v = Int(args.removeFirst()), v > 0 else { fail(.usage, "bad_argument") }
        return v
    }
    while !args.isEmpty {
        let a = args.removeFirst()
        switch a {
        case "--version": mode = "version"
        case "--self-test": mode = "self-test"
        case "--max-bytes": limits.maxBytes = intValue(a)
        case "--max-long-side": limits.maxLongSide = intValue(a)
        case "--max-pixels": limits.maxPixels = intValue(a)
        case "--max-seconds": limits.maxSeconds = UInt32(min(intValue(a), 3600))
        default: fail(.usage, "bad_argument")
        }
    }
}

if mode == "version" {
    FileHandle.standardOutput.write(Data((helperVersion + "\n").utf8))
    exit(ExitCode.ok.rawValue)
}

// 자기 시한 — 호출자(app/ocr.py)가 먼저 프로세스 그룹을 끝내지만, 호출자가 비정상 종료돼도
// 도우미가 영원히 남지 않게 한다. SIGALRM 기본 동작 = 종료.
signal(SIGALRM, SIG_DFL)
alarm(limits.maxSeconds)

// ---------------------------------------------------------------- 형식 판별(디코드 전)

let heifBrands: Set<String> = ["heic", "heix", "heim", "heis", "hevc", "hevx", "hevm", "hevs"]

func ascii(_ b: ArraySlice<UInt8>) -> String { String(decoding: b, as: UTF8.self) }

func sniffFormat(_ data: Data) -> String? {
    let head = [UInt8](data.prefix(4096))
    if head.count >= 3, head[0] == 0xFF, head[1] == 0xD8, head[2] == 0xFF { return "jpeg" }
    if head.count >= 8, head[0..<8].elementsEqual([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A]) { return "png" }
    if head.count >= 12, ascii(head[0..<4]) == "RIFF", ascii(head[8..<12]) == "WEBP" { return "webp" }
    if head.count >= 4,
       head[0..<4].elementsEqual([0x49, 0x49, 0x2A, 0x00]) || head[0..<4].elementsEqual([0x4D, 0x4D, 0x00, 0x2A]) {
        return "tiff"
    }
    if head.count >= 12, ascii(head[4..<8]) == "ftyp" {
        let boxSize = Int(head[0]) << 24 | Int(head[1]) << 16 | Int(head[2]) << 8 | Int(head[3])
        let major = ascii(head[8..<12])
        if heifBrands.contains(major) { return "heic" }
        if major == "mif1" || major == "msf1" {
            // mif1 은 AVIF 도 쓴다 — 호환 브랜드에 HEIF 계열이 있을 때만 받는다.
            let end = min(max(boxSize, 16), head.count)
            var i = 16
            while i + 4 <= end {
                if heifBrands.contains(ascii(head[i..<(i + 4)])) { return "heic" }
                i += 4
            }
        }
    }
    return nil
}

let allowedTypes: Set<String> = [
    "public.jpeg", "public.png", "public.heic", "public.heif", "org.webmproject.webp", "public.tiff",
]

// ---------------------------------------------------------------- 인식

struct Line {
    let text: String
    let confidence: Double
    let box: [String: Double]
}

struct Recognition {
    let format: String
    let bytes: Int
    let pixelWidth: Int
    let pixelHeight: Int
    let orientation: UInt32
    let revision: Int
    let lines: [Line]
    let recognizeMs: Double
}

func clamp01(_ v: Double) -> Double { v.isFinite ? min(max(v, 0), 1) : 0 }

func recognize(_ data: Data, _ limits: Limits) -> Recognition {
    guard let format = sniffFormat(data) else { fail(.unsupported, "unsupported_format") }

    let noCache = [kCGImageSourceShouldCache: false] as CFDictionary
    guard let src = CGImageSourceCreateWithData(data as CFData, noCache) else { fail(.undecodable, "undecodable") }
    guard let type = CGImageSourceGetType(src) as String? else { fail(.undecodable, "undecodable") }
    guard allowedTypes.contains(type) else { fail(.unsupported, "unsupported_format") }
    guard CGImageSourceGetCount(src) >= 1,
          let props = CGImageSourceCopyPropertiesAtIndex(src, 0, noCache) as? [CFString: Any],
          let width = props[kCGImagePropertyPixelWidth] as? Int,
          let height = props[kCGImagePropertyPixelHeight] as? Int,
          width > 0, height > 0
    else { fail(.undecodable, "undecodable") }

    // 압축 폭탄 방어 — 헤더 속성만 보고 판단한다(아직 픽셀을 풀지 않았다). 몸통 상태 검사보다 먼저.
    if max(width, height) > limits.maxLongSide || width * height > limits.maxPixels {
        fail(.dimensions, "dimensions_exceeded")
    }
    guard CGImageSourceGetStatus(src) == .statusComplete,
          CGImageSourceGetStatusAtIndex(src, 0) == .statusComplete
    else { fail(.undecodable, "undecodable") }

    var orientation = CGImagePropertyOrientation.up
    if let raw = props[kCGImagePropertyOrientation] as? UInt32, let o = CGImagePropertyOrientation(rawValue: raw) {
        orientation = o
    }

    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.recognitionLanguages = ["ko-KR", "en-US"]
    request.usesLanguageCorrection = false
    request.automaticallyDetectsLanguage = false
    let handler = VNImageRequestHandler(data: data, orientation: orientation, options: [:])

    let started = DispatchTime.now().uptimeNanoseconds
    do {
        try handler.perform([request])
    } catch {
        let ns = error as NSError
        if ns.domain == VNErrorDomain,
           ns.code == VNErrorCode.invalidImage.rawValue || ns.code == VNErrorCode.invalidFormat.rawValue {
            fail(.undecodable, "undecodable")
        }
        fail(.vision, "vision_error")
    }
    let elapsed = Double(DispatchTime.now().uptimeNanoseconds - started) / 1_000_000

    // 정렬은 실측 스크립트와 같다: 위→아래(midY 내림차순, ±0.01 은 같은 높이), 같은 높이면 왼→오른.
    let observations = (request.results ?? []).sorted { a, b in
        let ay = a.boundingBox.midY, by = b.boundingBox.midY
        if abs(ay - by) > 0.01 { return ay > by }
        return a.boundingBox.minX < b.boundingBox.minX
    }
    var lines: [Line] = []
    for obs in observations {
        guard let top = obs.topCandidates(1).first else { continue }
        let b = obs.boundingBox
        // Vision 은 왼쪽 아래 원점 → 왼쪽 위 원점(y = 1 − minY − height). 가장자리 글자의 미세한 범위 밖 값은 0~1 로 자른다.
        let x0 = clamp01(Double(b.minX)), x1 = clamp01(Double(b.maxX))
        let y0 = clamp01(1 - Double(b.maxY)), y1 = clamp01(1 - Double(b.minY))
        let conf = Double(top.confidence)
        lines.append(Line(
            text: top.string,
            confidence: conf.isFinite ? min(max(conf, 0), 1) : 0,
            box: ["x": x0, "y": y0, "w": max(x1 - x0, 0), "h": max(y1 - y0, 0)]
        ))
    }
    return Recognition(
        format: format, bytes: data.count, pixelWidth: width, pixelHeight: height,
        orientation: orientation.rawValue, revision: request.revision, lines: lines, recognizeMs: elapsed
    )
}

func engineInfo(revision: Int) -> [String: Any] {
    [
        "name": "apple-vision",
        "request": "VNRecognizeTextRequest",
        "revision": revision,
        "os_version": ProcessInfo.processInfo.operatingSystemVersionString,
        "recognition_level": "accurate",
        "languages": ["ko-KR", "en-US"],
        "language_correction": false,
        "automatic_language_detection": false,
    ]
}

func emit(_ object: [String: Any]) -> Never {
    guard let data = try? JSONSerialization.data(withJSONObject: object, options: []) else {
        fail(.internalError, "encode_failed")
    }
    FileHandle.standardOutput.write(data)
    FileHandle.standardOutput.write(Data("\n".utf8))
    exit(ExitCode.ok.rawValue)
}

// ---------------------------------------------------------------- 자체 시험(합성 이미지, 메모리 안에서만)

let selfTestLines = ["HOME OCR 2026", "자체 시험 확인"]

func renderSelfTestPNG(_ texts: [String]) -> Data? {
    let width = 1600, rowHeight = 180
    let height = rowHeight * texts.count + 120
    guard let ctx = CGContext(
        data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0,
        space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
    ) else { return nil }
    ctx.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
    ctx.fill(CGRect(x: 0, y: 0, width: width, height: height))
    let font = CTFontCreateWithName("AppleSDGothicNeo-Bold" as CFString, 110, nil)
    let attrs: [NSAttributedString.Key: Any] = [
        NSAttributedString.Key(kCTFontAttributeName as String): font,
        NSAttributedString.Key(kCTForegroundColorAttributeName as String): CGColor(red: 0, green: 0, blue: 0, alpha: 1),
    ]
    for (i, text) in texts.enumerated() {
        let line = CTLineCreateWithAttributedString(NSAttributedString(string: text, attributes: attrs))
        ctx.textPosition = CGPoint(x: 80, y: height - 60 - rowHeight * (i + 1) + 40)
        CTLineDraw(line, ctx)
    }
    guard let image = ctx.makeImage() else { return nil }
    let out = NSMutableData()
    guard let dest = CGImageDestinationCreateWithData(out as CFMutableData, "public.png" as CFString, 1, nil) else {
        return nil
    }
    CGImageDestinationAddImage(dest, image, nil)
    guard CGImageDestinationFinalize(dest) else { return nil }
    return out as Data
}

func compact(_ s: String) -> String {
    s.precomposedStringWithCanonicalMapping.uppercased().filter { !$0.isWhitespace }
}

if mode == "self-test" {
    guard let png = renderSelfTestPNG(selfTestLines) else { fail(.internalError, "self_test_render_failed") }
    let r = recognize(png, limits)
    let seen = compact(r.lines.map(\.text).joined())
    let matched = selfTestLines.filter { seen.contains(compact($0)) }.count
    let pass = matched == selfTestLines.count
    var engine = engineInfo(revision: r.revision)
    engine["helper_version"] = helperVersion
    // 인식 글자 원문은 내지 않는다 — 일치 여부와 개수만.
    let object: [String: Any] = [
        "self_test": pass ? "pass" : "fail",
        "expected": selfTestLines.count,
        "matched": matched,
        "line_count": r.lines.count,
        "recognize_ms": r.recognizeMs,
        "engine": engine,
    ]
    guard let data = try? JSONSerialization.data(withJSONObject: object, options: []) else {
        fail(.internalError, "encode_failed")
    }
    FileHandle.standardOutput.write(data)
    FileHandle.standardOutput.write(Data("\n".utf8))
    exit(pass ? ExitCode.ok.rawValue : ExitCode.selfTestMismatch.rawValue)
}

// ---------------------------------------------------------------- 기본: 표준 입력 → 인식

var input = Data()
while true {
    let chunk: Data
    do {
        chunk = try FileHandle.standardInput.read(upToCount: 1 << 20) ?? Data()
    } catch {
        fail(.internalError, "stdin_read_failed")
    }
    if chunk.isEmpty { break }
    input.append(chunk)
    if input.count > limits.maxBytes { fail(.inputTooLarge, "input_too_large") }
}

let result = recognize(input, limits)
input = Data()  // 이미지 바이트를 일찍 놓는다(출력 직렬화 동안 들고 있지 않게)
emit([
    "helper_version": helperVersion,
    "engine": engineInfo(revision: result.revision),
    "image": [
        "format": result.format,
        "bytes": result.bytes,
        "pixel_width": result.pixelWidth,
        "pixel_height": result.pixelHeight,
        "exif_orientation": Int(result.orientation),
    ],
    "lines": result.lines.map { ["text": $0.text, "confidence": $0.confidence, "box": $0.box] as [String: Any] },
    "recognize_ms": result.recognizeMs,
])
