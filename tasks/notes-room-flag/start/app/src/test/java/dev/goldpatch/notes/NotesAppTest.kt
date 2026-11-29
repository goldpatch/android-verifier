package dev.goldpatch.notes

import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.assertNotSame
import org.junit.Assert.assertSame
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class NotesAppTest {

    private val app: NotesApp = ApplicationProvider.getApplicationContext()

    @Test
    fun repository_isSharedUntilReset() {
        val first = app.repository()
        assertSame(first, app.repository())

        app.resetRepository()
        val second = app.repository()
        assertNotSame(first, second)
        second.close()
    }
}
