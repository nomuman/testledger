import XCTest

final class LoginUITests: XCTestCase {
    func testLogin() {
        let app = XCUIApplication()
        app.launch()
        sleep(2)
        app.buttons["Login"].tap()
        XCTAssertTrue(app.staticTexts["Home"].waitForExistence(timeout: 5))
    }
}
