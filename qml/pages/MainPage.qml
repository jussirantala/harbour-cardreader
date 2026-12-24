import QtQuick 2.0
import Sailfish.Silica 1.0

Page {
    id: page

    SilicaFlickable {
        anchors.fill: parent
        contentHeight: column.height + Theme.paddingLarge

        PullDownMenu {
            visible: app.card !== null
            MenuItem {
                text: qsTr("Clear")
                onClicked: {
                    app.card = null
                    app.message = ""
                    app.resetReader()
                }
            }
        }

        Column {
            id: column
            width: parent.width

            PageHeader { title: qsTr("Card Reader") }

            // ------------------------------------------------ status
            Item {
                width: parent.width
                height: statusColumn.height + 2 * Theme.paddingLarge
                visible: app.card === null || app.nfcState !== "waiting"

                Column {
                    id: statusColumn
                    anchors.centerIn: parent
                    width: parent.width - 2 * Theme.horizontalPageMargin
                    spacing: Theme.paddingLarge

                    BusyIndicator {
                        anchors.horizontalCenter: parent.horizontalCenter
                        size: BusyIndicatorSize.Large
                        running: app.nfcState === "reading" || app.nfcState === "starting"
                        visible: running
                    }

                    Icon {
                        anchors.horizontalCenter: parent.horizontalCenter
                        source: "image://theme/icon-l-nfc"
                        visible: app.nfcState === "waiting" && app.card === null
                    }

                    Label {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.Wrap
                        color: Theme.highlightColor
                        font.pixelSize: Theme.fontSizeLarge
                        text: {
                            switch (app.nfcState) {
                            case "off": return qsTr("NFC is off")
                            case "reading": return qsTr("Reading card... keep it still")
                            case "error": return qsTr("Cannot talk to the NFC service")
                            case "starting": return ""
                            default: return app.card === null
                                     ? qsTr("Hold a bank card against the back of the phone")
                                     : ""
                            }
                        }
                        visible: text !== ""
                    }

                    Button {
                        anchors.horizontalCenter: parent.horizontalCenter
                        visible: app.nfcState === "off"
                        text: qsTr("Turn on NFC")
                        onClicked: app.enableNfc()
                    }
                }
            }

            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * x
                visible: app.message !== ""
                wrapMode: Text.Wrap
                horizontalAlignment: Text.AlignHCenter
                color: Theme.errorColor
                text: app.message

            }

            // ------------------------------------------------ result
            Column {
                width: parent.width
                visible: app.card !== null

                SectionHeader { text: qsTr("Card") }

                Label {
                    x: Theme.horizontalPageMargin
                    width: parent.width - 2 * x
                    font.pixelSize: Theme.fontSizeExtraLarge
                    font.family: "monospace"
                    fontSizeMode: Text.HorizontalFit
                    color: Theme.highlightColor
                    text: !app.card ? ""
                          : app.card.pan === "" ? qsTr("(number not available)")
                          : app.card.pan
                }

                Label {
                    x: Theme.horizontalPageMargin
                    width: parent.width - 2 * x
                    wrapMode: Text.Wrap
                    visible: app.card !== null && app.card.pan !== "" && !app.card.pan_valid
                    color: Theme.errorColor
                    font.pixelSize: Theme.fontSizeSmall
                    text: qsTr("Checksum mismatch, read may be incomplete")
                }

                Item { width: 1; height: Theme.paddingMedium }

                Repeater {
                    model: app.card ? app.card.fields : []
                    DetailItem {
                        label: modelData[0]
                        value: modelData[1]
                    }
                }

                SectionHeader {
                    text: qsTr("Transactions stored on the card")
                    visible: app.card !== null && app.card.log.length > 0
                }

                Repeater {
                    model: app.card ? app.card.log : []
                    ListItem {
                        contentHeight: Theme.itemSizeSmall
                        Label {
                            id: dateLabel
                            x: Theme.horizontalPageMargin
                            anchors.verticalCenter: parent.verticalCenter
                            font.pixelSize: Theme.fontSizeSmall
                            color: Theme.secondaryColor
                            text: modelData.date
                        }
                        Label {
                            anchors {
                                left: dateLabel.right; leftMargin: Theme.paddingMedium
                                right: amountLabel.left; rightMargin: Theme.paddingMedium
                                verticalCenter: parent.verticalCenter
                            }
                            truncationMode: TruncationMode.Fade
                            textFormat: Text.PlainText
                            text: modelData.merchant
                        }
                        Label {
                            id: amountLabel
                            anchors {
                                right: parent.right; rightMargin: Theme.horizontalPageMargin
                                verticalCenter: parent.verticalCenter
                            }
                            text: modelData.amount + " " + modelData.currency
                        }
                    }
                }

                Label {
                    x: Theme.horizontalPageMargin
                    width: parent.width - 2 * x

                    wrapMode: Text.Wrap
                    font.pixelSize: Theme.fontSizeExtraSmall
                    color: Theme.secondaryColor
                    text: qsTr("Tap another card to read it. This is the public data any "
                               + "payment terminal can read. It cannot be used to pay, and "
                               + "nothing is saved.")
                }
            }
        }

        VerticalScrollDecorator { }
    }
}
