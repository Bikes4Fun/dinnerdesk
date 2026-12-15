package build.computerscience.dinnerdesk.data

import java.io.File
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Test

class IngredientNotesTest {
    @Test fun notesMatchTheSharedPlatformContract() {
        val root = generateSequence(File(requireNotNull(System.getProperty("user.dir")))) { it.parentFile }
            .first { File(it, "tests/fixtures/ingredient_notes.json").isFile }
        val cases = Json.parseToJsonElement(File(root, "tests/fixtures/ingredient_notes.json").readText())
            .jsonObject.getValue("cases").jsonArray
        for (element in cases) {
            val c = element.jsonObject
            val quantity = c.getValue("quantity").jsonPrimitive.content
            assertEquals(quantity, c.getValue("stripped").jsonPrimitive.content, withoutNotes(quantity))
            assertEquals(
                quantity,
                c.getValue("expected").jsonPrimitive.content,
                scaleAmount(quantity, c.getValue("base").jsonPrimitive.int, c.getValue("servings").jsonPrimitive.int),
            )
        }
    }
}
