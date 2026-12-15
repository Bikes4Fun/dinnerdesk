"""Exercise the SwiftUI recipe layout on macOS with deterministic control sizes."""
from pathlib import Path
import subprocess
import tempfile

source = (Path(__file__).resolve().parents[1] / "dinnerdesk/RecipesView.swift").read_text()
layout = source[source.index("private struct RecipeMetadata"):source.index("private struct CookStepRow")]
check = """
@MainActor
func verify(_ width: CGFloat, time: CGFloat = 70, expectedHeight: Int) {
  let row = RecipeMetadata {
    Color.blue.frame(width: time, height: 44)
  } servings: {
    Color.green.frame(width: 146, height: 44)
  } badge: {
    Color.red.frame(width: 151, height: 44)
  }
  let renderer = ImageRenderer(content: row.padding(.horizontal, 16))
  renderer.proposedSize = ProposedViewSize(width: width, height: nil)
  guard let image = renderer.cgImage else { fatalError("Render failed") }
  print(width, image.width, image.height)
  precondition(image.width == Int(width) && image.height == expectedHeight)
}

for width: CGFloat in [320, 375, 390, 393, 414] {
  verify(width, expectedHeight: 96)
}
verify(440, expectedHeight: 44)
verify(320, time: 150, expectedHeight: 148)
"""
with tempfile.TemporaryDirectory() as folder:
    script = Path(folder) / "main.swift"
    script.write_text("import SwiftUI\n" + layout + check)
    subprocess.run(["swift", "-swift-version", "6", str(script)], check=True)
