package build.computerscience.dinnerdesk.data

import java.io.IOException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.async
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test

class PendingWritesTest {
    @Test fun changingPortionsBackWhileTheFirstSaveIsPendingStillSavesTheFinalValue() = runBlocking {
        val started = CompletableDeferred<Unit>()
        val release = CompletableDeferred<Unit>()
        val writes = mutableListOf<Int>()
        val writer = PreferenceWriter<Int> {
            if (it == 5) { started.complete(Unit); release.await() }
            writes.add(it)
        }
        writer.load { 4 }
        val first = async(start = CoroutineStart.UNDISPATCHED) { writer.save(5) }
        started.await()
        val second = async(start = CoroutineStart.UNDISPATCHED) { writer.save(4) }
        release.complete(Unit)
        first.await(); second.await()
        assertEquals(listOf(5, 4), writes)
        writer.save(4)
        assertEquals(listOf(5, 4), writes)
    }

    @Test fun aFailedWriteDoesNotPreventRetryingThePreviousSavedValue() = runBlocking {
        var shouldFail = true
        val writes = mutableListOf<Int>()
        val writer = PreferenceWriter<Int> {
            if (shouldFail) throw IOException("response lost")
            writes.add(it)
        }
        writer.load { 4 }
        try { writer.save(5); fail("expected failure") } catch (_: IOException) { }
        shouldFail = false
        writer.save(4)
        assertEquals(listOf(4), writes)
    }

    @Test fun aFailedInitialLoadDoesNotPreventSaving() = runBlocking {
        val writes = mutableListOf<Int>()
        val writer = PreferenceWriter<Int> { writes.add(it) }
        try { writer.load { throw IOException("offline") }; fail("expected failure") } catch (_: IOException) { }
        writer.save(6)
        assertEquals(listOf(6), writes)
    }

    @Test fun queuedAisleEditsUseOnlyThePreviousSuccessfulRevision() = runBlocking {
        val writes = mutableListOf<Map<String, Any?>>()
        val started = CompletableDeferred<Unit>()
        val release = CompletableDeferred<Unit>()
        val writer = GroceryListWriter("aisles", "loaded") {
            writes.add(it)
            if (writes.size == 1) { started.complete(Unit); release.await() }
            "saved"
        }
        val first = listOf(mapOf("id" to "rice", "number" to "1"))
        val second = listOf(mapOf("id" to "rice", "number" to "12"))
        val one = async(start = CoroutineStart.UNDISPATCHED) { writer.save(first) }
        started.await()
        val two = async(start = CoroutineStart.UNDISPATCHED) { writer.save(second) }
        release.complete(Unit)
        one.await(); two.await()
        writer.save(second) // Leaving the screen after pressing Done.
        assertEquals(listOf(
            mapOf("aisles" to first, "expected_revisions" to mapOf("aisles" to "loaded")),
            mapOf("aisles" to second, "expected_revisions" to mapOf("aisles" to "saved")),
        ), writes)
    }

    @Test fun pantryFailureRetainsOnlyUnsavedSelectionsAndCanRetryThem() = runBlocking {
        val saved = mutableListOf<String>()
        val result = savePantrySelection(listOf("salt", "rice", "beans")) {
            if (it == "rice") throw IOException("offline")
            saved.add(it)
        }
        assertEquals(listOf("salt"), saved)
        assertEquals(listOf("rice", "beans"), result.remaining)
        assertNotNull(result.failure)
        val retry = savePantrySelection(result.remaining) { saved.add(it) }
        assertTrue(retry.remaining.isEmpty())
        assertEquals(listOf("salt", "rice", "beans"), saved)
    }
}
