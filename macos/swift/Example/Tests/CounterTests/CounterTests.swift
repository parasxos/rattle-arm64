// SPDX-License-Identifier: Apache-2.0
import Counters
import XCTest

final class CounterTests: XCTestCase {
    func testRange() {
        let asciiDigits = RangeFilter(low: 48, high: 57)
        let count: UInt32 = count_between(Array("4 cats, 12 dogs".utf8), asciiDigits)
        XCTAssertEqual(count, 3)
        XCTAssertEqual(count_between([], asciiDigits), 0)
    }
}
