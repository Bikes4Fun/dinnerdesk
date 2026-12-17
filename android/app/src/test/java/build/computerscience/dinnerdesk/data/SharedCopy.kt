package build.computerscience.dinnerdesk.data

// Local JVM tests have no Android application startup or AssetManager.
internal fun loadSharedCopy() {
    val stream = checkNotNull(Copy::class.java.getResourceAsStream("/copy.json")) {
        "Missing shared copy.json on the test classpath"
    }
    Copy.loadJson(stream.bufferedReader().use { it.readText() })
}
