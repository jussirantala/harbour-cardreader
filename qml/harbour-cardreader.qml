import QtQuick 2.0
import Sailfish.Silica 1.0
import io.thp.pyotherside 1.4
import "pages"

ApplicationWindow {
    id: app

    // "starting", "off", "waiting", "reading", "error"
    property string nfcState: "starting"
    property var card: null
    property string message: ""
    // True once the Python backend module is imported; calls before that fail.
    property bool backendReady: false

    initialPage: Component { MainPage { } }
    cover: Qt.resolvedUrl("cover/CoverPage.qml")
    allowedOrientations: defaultAllowedOrientations

    function enableNfc() {
        if (!backendReady) return
        py.call("backend.backend.enable_nfc", [], function(err) {
            if (err) message = qsTr("Turn on NFC in Settings > NFC.")
        })
    }

    // Lets the backend read a card that is still in the field after "Clear".
    function resetReader() {
        if (backendReady) py.call("backend.backend.reset", [])
    }

    Python {
        id: py

        Component.onCompleted: {
            addImportPath(Qt.resolvedUrl("../python"))
            setHandler("state", function(s) {
                nfcState = s
                if (s === "reading") message = ""
            })
            setHandler("result", function(r) {
                card = r
                message = ""
            })
            setHandler("failed", function(m) {
                message = m
            })
            importModule("backend", function() {
                backendReady = true
                call("backend.backend.set_active",
                     [Qt.application.state === Qt.ApplicationActive])
                call("backend.backend.start", [])
            })
        }

        onError: {
            console.log("python error: " + traceback)
            nfcState = "error"
            message = traceback
        }
    }

    Connections {
        target: Qt.application
        onStateChanged: {
            if (app.backendReady)
                py.call("backend.backend.set_active",
                        [Qt.application.state === Qt.ApplicationActive])
        }
    }
}
