package com.example

import androidx.test.espresso.Espresso.onView
import androidx.test.espresso.action.ViewActions.click
import androidx.test.espresso.matcher.ViewMatchers.withId
import org.junit.Test

class LoginTest {
    @Test
    fun espressoLogin() {
        Thread.sleep(2000)
        onView(withId(R.id.login)).perform(click())
    }
}
