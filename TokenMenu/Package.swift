// swift-tools-version:5.9
import PackageDescription

let package = Package(
    name: "TokenMenu",
    platforms: [
        .macOS(.v13)
    ],
    targets: [
        .target(
            name: "TokenCore",
            path: "Sources/TokenCore"
        ),
        .executableTarget(
            name: "TokenMenu",
            dependencies: ["TokenCore"],
            path: "Sources/TokenMenu"
        ),
        .testTarget(
            name: "TokenMenuTests",
            dependencies: ["TokenCore"],
            path: "Tests/TokenMenuTests"
        ),
    ]
)
