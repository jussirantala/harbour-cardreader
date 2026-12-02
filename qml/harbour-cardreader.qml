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
    property bool showFull: false

    initialPage: Component { MainPage { } }
    cover: Qt.resolvedUrl("cover/CoverPage.qml")
    allowedOrientations: defaultAllowedOrientations

    function enableNfc() {
        py.call("backend.backend.enable_nfc", [], function(err) {
            if (err) message = qsTr("Turn on NFC in Settings > NFC.")
        })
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
                showFull = false
                message = ""
            })
            setHandler("failed", function(m) {
                message = m
            })
            importModule("backend", function() {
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
        onStateChanged: py.call("backend.backend.set_active",
                                [Qt.application.state === Qt.ApplicationActive])
    }
}
