package dev.goldpatch.notes

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class FeatureFlagsTest {

    private val context: Context = ApplicationProvider.getApplicationContext()

    @Test
    fun roomStorage_isOffByDefault() {
        assertFalse(FeatureFlags(context).isRoomStorage())
    }

    @Test
    fun setRoomStorage_isReadBackByANewInstance() {
        FeatureFlags(context).setRoomStorage(true)
        assertTrue(FeatureFlags(context).isRoomStorage())

        FeatureFlags(context).setRoomStorage(false)
        assertFalse(FeatureFlags(context).isRoomStorage())
    }
}
