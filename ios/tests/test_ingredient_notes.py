"""Run the real Quantity.swift against the cross-platform notes fixture on a Mac with Xcode."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
source = (root / 'ios/dinnerdesk/Quantity.swift').read_text(encoding='utf-8')
check = r'''
import Foundation

enum Copy { static func text(_ key: String) -> String { key } }

struct Case: Decodable {
  let quantity: String
  let base: Int
  let servings: Int
  let stripped: String
  let expected: String
}
struct Fixture: Decodable { let cases: [Case] }

@main struct Check {
  static func main() throws {
    let data = try Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[1]))
    for c in try JSONDecoder().decode(Fixture.self, from: data).cases {
      precondition(withoutNotes(c.quantity) == c.stripped, c.quantity)
      precondition(scaleAmount(c.quantity, from: c.base, to: c.servings) == c.expected, c.quantity)
    }
    print("PASS: iOS shared ingredient notes contract")
  }
}
'''
with tempfile.TemporaryDirectory() as directory:
    scratch = Path(directory)
    (scratch / 'Quantity.swift').write_text(source, encoding='utf-8')
    (scratch / 'Check.swift').write_text(check, encoding='utf-8')
    subprocess.run(['xcrun', 'swiftc', '-module-cache-path', str(scratch / 'cache'),
                    str(scratch / 'Quantity.swift'), str(scratch / 'Check.swift'), '-o', str(scratch / 'check')], check=True)
    subprocess.run([str(scratch / 'check'), str(root / 'tests/fixtures/ingredient_notes.json')], check=True)
