"""Translations of the messages Nervus shows in message boxes (Swedish and German; see :mod:`nervus.gui.i18n`).

A message is matched against English templates in which ``{}`` stands for a part that changes (a file name, an
error); the translation puts the parts back by number (``{0}``, ``{1}``), so a language may change their order.
A message that matches no template stays English. Error texts from libraries (the ``{}`` after "Could not read")
are not translated.
"""

from __future__ import annotations

import re
from functools import cache

_CLEAR_OBD = ("Clear the stored and pending trouble codes and the freeze frame?\n\nThis also resets the readiness "
              "monitors: the car is NOT ready for an emissions inspection until it has been driven enough again "
              "(often several days of normal driving). A fault that is still there sets its code again. Do this with "
              "the engine off and the ignition on.")  # fmt: skip
_FLASH = ("In the ECU now:\n{}\n\nTo be flashed: {}\n  {}\n  CRC-32 {}\n\nThe memory is backed up first if the ECU "
          "allows it, and flashed back if programming fails. The ECU is reset afterwards. Do this on a bench, never "
          "in a vehicle on the road.\n\nFlash?")  # fmt: skip
_CAN_SEND = ("Frames you send reach every ECU on this bus and can change how the vehicle behaves. Send only on a "
             "bench or with the vehicle standing still, never while driving.\n\nSend?")  # fmt: skip
_LIBRARY = ("{} is a program library: loading it runs its code on this computer, with your rights. Load it only if "
            "it comes from the ECU's supplier and you trust it.\n\nLoad it?")  # fmt: skip
_EPK = ("The ECU's software is {}, but the A2L file describes {}: its addresses may be wrong for this ECU. Writes "
        "stay off; load the A2L file of this software.")  # fmt: skip
_SEED_FILE = ("The experiment uses the seed and key file\n{}\n\nIt is Python code or a program library: load and run "
              "it only if you trust it. Load it?")  # fmt: skip

SV: dict[str, str] = {
    "Save changes to {}?": "Spara ändringarna i {0}?",
    "These files could not be read:\n{}": "De här filerna kunde inte läsas:\n{0}",
    "There is already a signal named {}.": "Det finns redan en signal som heter {0}.",
    "{} already has a signal named {}.": "{0} har redan en signal som heter {1}.",
    "Could not read {}:\n{}": "Kunde inte läsa {0}:\n{1}",
    "Could not connect:\n{}": "Kunde inte ansluta:\n{0}",
    "Could not write {}: {}": "Kunde inte skriva {0}: {1}",
    _CLEAR_OBD: "Radera de lagrade och väntande felkoderna och frysbilden?\n\nDet nollställer också "
                "beredskapsmonitorerna: bilen är INTE redo för en avgaskontroll förrän den har körts tillräckligt "
                "igen (ofta flera dagars vanlig körning). Ett fel som finns kvar sätter sin kod igen. Gör det med "
                "motorn avstängd och tändningen på.",
    "Clear every trouble code of the ECU? The readiness monitors start again.":
        "Radera alla styrenhetens felkoder? Beredskapsmonitorerna börjar om.",
    _FLASH: "I styrenheten nu:\n{0}\n\nSka flashas: {1}\n  {2}\n  CRC-32 {3}\n\nMinnet säkerhetskopieras först om "
            "styrenheten tillåter det, och flashas tillbaka om programmeringen misslyckas. Styrenheten startas om "
            "efteråt. Gör det på en bänk, aldrig i ett fordon på vägen.\n\nFlasha?",
    _CAN_SEND: "Meddelanden du skickar når varje styrenhet på bussen och kan ändra hur fordonet beter sig. Skicka "
               "bara på en bänk eller med fordonet stillastående, aldrig under körning.\n\nSkicka?",
    _LIBRARY: "{0} är ett programbibliotek: att ladda det kör dess kod på den här datorn, med dina rättigheter. Ladda "
              "det bara om det kommer från styrenhetens leverantör och du litar på det.\n\nLadda det?",
    _SEED_FILE: "Experimentet använder seed- och key-filen\n{0}\n\nDen är Python-kod eller ett programbibliotek: "
                "ladda och kör den bara om du litar på den. Ladda den?",
    _EPK: "Styrenhetens programvara är {0}, men A2L-filen beskriver {1}: dess adresser kan vara fel för den här "
          "styrenheten. Skrivning förblir avstängd; ladda A2L-filen för den här programvaran.",
    "Choose the A2L file of the image first.": "Välj först A2L-filen för minnesavbilden.",
    "Choose the ECU's A2L file first.": "Välj först styrenhetens A2L-fil.",
    "{} is outside the allowed range {} … {} of {} (from the A2L file); not written.":
        "{0} ligger utanför det tillåtna området {1} … {2} för {3} (från A2L-filen); inte skrivet.",
    "{} is not in a calibration memory segment; not written.":
        "{0} ligger inte i ett kalibreringssegment i minnet; inte skrivet.",
    "{}: {} → {} is a step of {} of its allowed range ({} … {}).\n\nWrite it?":
        "{0}: {1} → {2} är ett steg på {3} av det tillåtna området ({4} … {5}).\n\nSkriva det?",
    "{} has the ECU's values already.": "{0} har redan styrenhetens värden.",
    "{} characteristics differ from the ECU:\n\n{}\n\nWrite them to the ECU?":
        "{0} parametrar skiljer sig från styrenheten:\n\n{1}\n\nSkriva dem till styrenheten?",
    "Not everything was written:\n{}": "Allt skrevs inte:\n{0}",
}  # fmt: skip

DE: dict[str, str] = {
    "Save changes to {}?": "Änderungen an {0} speichern?",
    "These files could not be read:\n{}": "Diese Dateien konnten nicht gelesen werden:\n{0}",
    "There is already a signal named {}.": "Es gibt bereits ein Signal namens {0}.",
    "{} already has a signal named {}.": "{0} hat bereits ein Signal namens {1}.",
    "Could not read {}:\n{}": "{0} konnte nicht gelesen werden:\n{1}",
    "Could not connect:\n{}": "Verbindung fehlgeschlagen:\n{0}",
    "Could not write {}: {}": "{0} konnte nicht geschrieben werden: {1}",
    _CLEAR_OBD: "Die gespeicherten und anstehenden Fehlercodes und den Freeze Frame löschen?\n\nDas setzt auch die "
                "Bereitschafts-Monitore zurück: Das Auto ist NICHT bereit für eine Abgasuntersuchung, bis es wieder "
                "genug gefahren wurde (oft mehrere Tage normaler Fahrt). Ein Fehler, der noch da ist, setzt seinen "
                "Code wieder. Tun Sie das bei abgestelltem Motor und eingeschalteter Zündung.",
    "Clear every trouble code of the ECU? The readiness monitors start again.":
        "Alle Fehlercodes des Steuergeräts löschen? Die Bereitschafts-Monitore beginnen von vorn.",
    _FLASH: "Jetzt im Steuergerät:\n{0}\n\nZu flashen: {1}\n  {2}\n  CRC-32 {3}\n\nDer Speicher wird zuerst "
            "gesichert, wenn das Steuergerät es erlaubt, und zurückgeflasht, wenn die Programmierung fehlschlägt. "
            "Das Steuergerät wird danach neu gestartet. Tun Sie das auf einem Prüfstand, nie in einem Fahrzeug auf "
            "der Straße.\n\nFlashen?",
    _CAN_SEND: "Botschaften, die Sie senden, erreichen jedes Steuergerät an diesem Bus und können das Verhalten des "
               "Fahrzeugs ändern. Senden Sie nur auf einem Prüfstand oder bei stehendem Fahrzeug, nie während der "
               "Fahrt.\n\nSenden?",
    _LIBRARY: "{0} ist eine Programmbibliothek: Sie zu laden führt ihren Code auf diesem Rechner aus, mit Ihren "
              "Rechten. Laden Sie sie nur, wenn sie vom Lieferanten des Steuergeräts stammt und Sie ihr "
              "vertrauen.\n\nLaden?",
    _SEED_FILE: "Das Experiment verwendet die Seed-and-Key-Datei\n{0}\n\nSie ist Python-Code oder eine "
                "Programmbibliothek: Laden und starten Sie sie nur, wenn Sie ihr vertrauen. Laden?",
    _EPK: "Die Software des Steuergeräts ist {0}, aber die A2L-Datei beschreibt {1}: Ihre Adressen können für dieses "
          "Steuergerät falsch sein. Schreiben bleibt aus; laden Sie die A2L-Datei dieser Software.",
    "Choose the A2L file of the image first.": "Wählen Sie zuerst die A2L-Datei des Speicherabbilds.",
    "Choose the ECU's A2L file first.": "Wählen Sie zuerst die A2L-Datei des Steuergeräts.",
    "{} is outside the allowed range {} … {} of {} (from the A2L file); not written.":
        "{0} liegt außerhalb des erlaubten Bereichs {1} … {2} von {3} (aus der A2L-Datei); nicht geschrieben.",
    "{} is not in a calibration memory segment; not written.":
        "{0} liegt in keinem Applikationssegment des Speichers; nicht geschrieben.",
    "{}: {} → {} is a step of {} of its allowed range ({} … {}).\n\nWrite it?":
        "{0}: {1} → {2} ist ein Schritt von {3} des erlaubten Bereichs ({4} … {5}).\n\nSchreiben?",
    "{} has the ECU's values already.": "{0} hat bereits die Werte des Steuergeräts.",
    "{} characteristics differ from the ECU:\n\n{}\n\nWrite them to the ECU?":
        "{0} Kenngrößen unterscheiden sich vom Steuergerät:\n\n{1}\n\nIns Steuergerät schreiben?",
    "Not everything was written:\n{}": "Nicht alles wurde geschrieben:\n{0}",
}  # fmt: skip

TABLES = {"sv": SV, "de": DE}


@cache
def _pattern(template: str) -> re.Pattern[str]:
    parts = template.split("{}")
    return re.compile("(.*?)".join(re.escape(p) for p in parts), re.DOTALL)


def translate_message(text: str, table: dict[str, str]) -> str:
    """*text* in the table's language, if it matches a template (see the module docs); else *text* itself."""
    if not text or not table:
        return text
    if text in table and "{}" not in text:
        return table[text]
    for template, translation in table.items():
        if "{}" not in template:
            continue
        found = _pattern(template).fullmatch(text)
        if found is not None:
            return translation.format(*found.groups())
    return text
