import Foundation

/// Text with parenthetical notes dropped, the same rule as the server's without_notes:
/// "1 1/2 lb (about 1 6oz fillet per person)" is "1 1/2 lb". A package size right after the
/// amount ("1 (14 oz) can") is kept. Shared cases: tests/fixtures/ingredient_notes.json.
func withoutNotes(_ text: String) -> String {
  guard text.contains("(") else { return text }
  let paren = try! NSRegularExpression(pattern: #"\([^()]*\)"#)
  let packSize = try! NSRegularExpression(
    pattern: #"^\(\s*[\d./]+(?:\s+[\d./]+)*\s*(?:fl\s*oz|ounces?|oz|pounds?|lbs?|grams?|g|ml)\s*\)$"#,
    options: .caseInsensitive)
  let ns = text as NSString
  var out = ""
  var last = 0
  for match in paren.matches(in: text, range: NSRange(location: 0, length: ns.length)) {
    let before = ns.substring(to: match.range.location)
    let note = ns.substring(with: match.range)
    let keep =
      packSize.firstMatch(in: note, range: NSRange(location: 0, length: (note as NSString).length)) != nil
      && before.range(of: #"\d\s*$"#, options: .regularExpression) != nil
    out += ns.substring(with: NSRange(location: last, length: match.range.location - last))
    out += keep ? note : " "
    last = match.range.location + match.range.length
  }
  out += ns.substring(from: last)
  return out.replacingOccurrences(of: #"\s+"#, with: " ", options: .regularExpression)
    .replacingOccurrences(of: #"\s+([,;])"#, with: "$1", options: .regularExpression)
    .trimmingCharacters(in: CharacterSet(charactersIn: " ,;"))
}

/// Scale amounts and ranges while preserving units and package dimensions.
func scaleAmount(_ raw: String, from base: Int?, to servings: Int) -> String {
  let text = withoutNotes(raw)
  guard let base, base > 0, base != servings else { return text }
  var normalized = text
  for (glyph, fraction) in [
    "¼": "1/4", "½": "1/2", "¾": "3/4", "⅓": "1/3", "⅔": "2/3", "⅛": "1/8", "⅜": "3/8", "⅝": "5/8",
    "⅞": "7/8",
  ] {
    normalized = normalized.replacingOccurrences(of: glyph, with: " \(fraction) ")
  }
  normalized = normalized.replacingOccurrences(of: #"\s+"#, with: " ", options: .regularExpression)
    .trimmingCharacters(in: .whitespaces)
  let amountPattern = #"(?:\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?)"#
  let regex = try! NSRegularExpression(
    pattern: "^(\(amountPattern))(?:\\s*([-–])\\s*(\(amountPattern)))?")
  guard
    let match = regex.firstMatch(
      in: normalized, range: NSRange(normalized.startIndex..., in: normalized)),
    let full = Range(match.range, in: normalized),
    let first = Range(match.range(at: 1), in: normalized)
  else { return text }
  func scaled(_ raw: Substring) -> String {
    let value =
      raw.split(whereSeparator: { $0.isWhitespace }).reduce(0.0) { sum, part in
        let fraction = part.split(separator: "/")
        if fraction.count == 2 {
          let denominator = Double(fraction[1])!
          precondition(denominator != 0, Copy.text("ui.invalid.zerodenominator.ingredient.quantity"))
          return sum + Double(fraction[0])! / denominator
        }
        return sum + Double(part)!
      } * Double(servings) / Double(base)
    return String(format: "%.3f", locale: Locale(identifier: "en_US_POSIX"), value)
      .replacingOccurrences(of: #"\.?0+$"#, with: "", options: .regularExpression)
  }
  var result = scaled(normalized[first])
  if let second = Range(match.range(at: 3), in: normalized),
    let separator = Range(match.range(at: 2), in: normalized)
  {
    result += normalized[separator] + scaled(normalized[second])
  }
  return result + normalized[full.upperBound...]
}
