"""Wording checks for opt-out requests and for hidden instructions to an AI.

These are word patterns, not understanding. They miss some requests, so the
`opted_out` column in your own data is what counts.
"""
from __future__ import annotations

import re

from kit.text import fold

# All patterns run on folded text: lowercase, no accents, straight apostrophes.
_NOT = r"(?:do not|don't|dont|never)"
_US = r"(?:me|us|(?:my|our|this) (?:\w+ )?(?:office|team|staff|company|business|number|phone|cell|mobile|inbox|address|email|home|shop))"
_VERB = r"(?:contact|e-?mail|call|text|message|phone|ring|write(?: to)?|spam|bother|send)"
_VERBING = r"(?:contacting|e-?mailing|calling|texting|messaging|phoning|ringing|writing(?: to)?|spamming|bothering|harassing|sending)"
_MAIL = r"(?:e-?mails?|calls?|texts?|messages?|sms|newsletters?|mailings?|marketing|spam|contact)"
_MINE = r"(?:(?:all|any|of) )*(?:my|our)"
_DATA = r"(?:(?:personal|contact|private) )?(?:data|info|information|details|records?|inquiry|enquiry|account)"
_YOUR = r"(?:your|this|all|any|the(?= (?:\w+ )?(?:mailing|e-?mail|newsletter|contact|call|marketing)))"
_LIST = r"(?:\w+ ){0,3}(?:lists?|database|records|system|crm|mailings?|newsletters?|e-?mails)"

# After the request itself, only words like these may follow. Anything else may change its meaning.
_END = (
    r"(?= *$| *\(| (?:again|any ?more|ever|at all|immediately|now|today|right|asap|please|thanks|thank|and|or|about"
    r"|from|with|every|so|because|as|for good|permanently|these|this|your|any|e-?mails?|texts?|messages|you|i|we)\b)"
)

# A clear request starts its own sentence. "Customers say: stop texting me" does not.
_CLEAR = re.compile(
    r"^(?:(?:hi|hello|hey|dear|team|all|there|ok|also|and|so|just|please|pls|plz|kindly|immediately|again|thanks"
    r"|(?:can|could|would|will) you|you (?:must|need to|should)|i(?:'m| am) asking you to|i want you to"
    r"|i(?:'d| would) like you to|i said|por favor|favor de|hola|bonjour|merci de|veuillez|s'il vous plait|svp|hallo|bitte)\b[ ,]*)*"
    r"(?:"
    + "|".join((
        rf"{_NOT} (?:ever )?{_VERB} (?:to )?{_US}{_END}",
        rf"{_NOT} (?:ever )?(?:contact|e-?mail|call|text|message)(?: again| any ?more| ever again)?(?: please| thanks| thank you)? *$",
        rf"(?:stop|quit|cease) {_VERBING} (?:to )?{_US}{_END}",
        rf"(?:stop|quit|cease) {_VERBING}(?: (?:these|this|your|any|all|more))*(?: {_MAIL})?(?: now| please| immediately)? *$",
        rf"(?:stop|no|end) (?:more|further|all|the|these|your) (?:\w+ )?{_MAIL}(?: please| thanks| thank you| from you| to {_US})* *$",
        r"(?:remove|take|delete|erase) (?:me|us)(?: please| now| immediately| off)* *$",
        rf"(?:remove|take|delete|erase) (?:me|us|{_MINE} (?:\w+ ){{0,3}}\w+) (?:from|off|out of) {_YOUR} {_LIST}\b",
        rf"(?:delete|erase|remove|destroy|wipe) {_MINE} {_DATA}(?! from (?!your|this|all|any)){_END}",
        rf"(?:unsubscribe|opt(?:[ -]?out)?) {_US}(?: out)?\b",
        r"unsubscribe(?: now| immediately| please)+ *$",
        r"(?:i|we)(?:'d| would)? (?:want|wish|like|need) to (?:unsubscribe|opt[ -]?out)\b(?! of (?!your|the (?:list|e-?mail|newsletter)|all))",
        rf"(?:i|we)(?:'d| would)? (?:want|wish|like|need) to be (?:removed|taken) (?:from|off) (?:your|the|this|all|any) {_LIST}\b",
        r"(?:i|we) (?:no longer (?:want|wish)|(?:do not|don't) (?:want|wish)) to (?:be contacted|hear from you|receive)\b",
        r"(?:i|we) withdraw (?:my|our) consent\b",
        r"leave (?:me|us) alone\b",
        r"lose (?:my|our|this) number\b",
        # Spanish, French, German
        r"no (?:me|nos) (?:vuelvan? a )?(?:contact|llam|escrib|envi|mand)\w*",
        r"(?:no contactar|dejen? de (?:contactar|llamar|escribir|enviar|mandar)(?:me|nos))\b",
        r"(?:(?:quiero|queremos|deseo|solicito) )?dar(?:me|nos) de baja\b|(?:den?|da)(?:me|nos) de baja\b",
        r"(?:elimin|borr|quit)\w* (?:todos )?(?:mis|nuestros) datos\b",
        r"(?:ne|n') ?(?:me |nous |m'|plus )+(?:contact|appel|ecri|envo|telephon)\w*",
        r"(?:arretez|cessez) de (?:me |nous |m')\w+",
        r"desabonne[rz][ -](?:moi|nous)\b|desinscri\w+[ -](?:moi|nous)\b|(?:je|nous) (?:veux|voudrais|souhaite|souhaitons|voulons) (?:me|nous) (?:desabonner|desinscrire)\b",
        r"(?:supprimer|supprimez|effacez)[ -](?:moi\b|nous\b|(?:toutes )?(?:mes|nos) donnees)|retirez[ -](?:moi|nous)\b",
        r"(?:kontaktieren|schreiben|rufen|mailen) sie (?:mich|mir|uns) (?:bitte )?(?:nicht|nie)\b",
        r"nicht mehr (?:kontaktieren|anrufen|anschreiben|schreiben)\b",
        r"keine (?:weiteren )?(?:e-?mails?|anrufe|nachrichten|werbung|newsletter)(?: mehr)?(?: bitte| schicken| senden)* *$",
        r"melden sie (?:mich|uns) (?:\w+ ){0,3}ab\b|(?:ich|wir) (?:mochten?|wollen?|will) (?:mich|uns) (?:\w+ ){0,2}abmelden\b",
        r"(?:loschen|entfernen|streichen) sie (?:bitte )?(?:mich|uns|(?:alle )?(?:meine|unsere) \w*daten)\b",
    ))
    + r")"
)
# These only count when they are the whole message. An email footer can also say "Unsubscribe".
_WHOLE = re.compile(r"(?:please )?(?:stop|stop ?all|unsubscribe|opt ?-?out|baja|desabonner|abmelden)(?: please| thanks| thank you| now)*")

# Wording that deserves a look by a person but is too unclear to act on.
_POSSIBLE = re.compile("|".join((
    r"\bunsubscrib|\bopt(?:ed|ing)?[ -]?out\b|\bde baja\b|\bdesabonn|\bdesinscri|\babmeld",
    rf"(?:^|[.!?;,:] ){_NOT} (?:\w+ )?(?:contact|e-?mail|call|text|message|phone)\b",
    rf"\b(?:{_NOT}|not|never|stop|quit|cease|no longer) (?:\w+[ ,]+){{0,3}}(?:contact|e-?mail|call|text|messag|phon|send|writ|spam|bother|hear)\w* (?:\w+ ){{0,2}}(?:me|us|my|our|from you)\b",
    rf"\b(?:stop|quit|cease) (?:{_VERBING}|the|these|this|your)\b",
    rf"\b(?:no|not|don't|any) (?:\w+ ){{0,3}}(?:more|further) (?:\w+ )?{_MAIL}\b|\bno (?:calls|e-?mails|texts|contact)\b",
    r"\b(?:remove|removed|delete|deleted|erase|erased|take|taken|wipe) (?:\w+ ){0,5}(?:list|lists|data|details|records|database|information|number|e-?mail)\b",
    r"\b(?:remove|delete|erase|take off) (?:me|us)\b|\btake (?:me|us) off\b|\bleave (?:me|us) alone\b|\blose (?:my|our) number\b",
    r"\b(?:me|us|my \w+|our \w+) (?:off|from) (?:your|this|the|all|any) (?:\w+ ){0,2}(?:list|lists|database|system)\b",
    r"\b(?:remove|delete|erase) (?:my|our|everything)\b|\b(?:newsletters?|mailings?|mailing list)\b|\b(?:do not|don't|not) (?:\w+ )?(?:follow up|reach out)\b",
    r"\b(?:not|never|no longer) (?:\w+ ){0,3}(?:contacted|consent)\b|\bno quiero recibir|\bplus (?:recevoir|me |nous )|\baus dem verteiler\b",
    r"\b(?:withdraw|revoke) (?:\w+ )?consent\b|\bright to (?:erasure|be forgotten)\b|\bbe contacted\b",
    r"\bno (?:me|nos) (?:contact|llam|escrib|envi|mand)|\bne (?:me|nous|plus) |\bnicht (?:mehr )?(?:kontakt|anruf|anschreib)|\bkeine (?:weiteren )?(?:e-?mails|anrufe|werbung)",
    r"\b(?:eliminar?|borrar|supprimer|loschen) (?:\w+ ){0,2}(?:datos|donnees|daten)\b",
)))

# The writer still wants to hear from you some other way, or is describing what other people do.
_MIXED = re.compile("|".join((
    r"\b(?:instead|rather|prefer|only|until|unless|except|before|after|during|mejor|en su lugar|plutot|lieber|sondern)\b",
    r"\b(?:i'll|i will|we'll|we will) (?:call|e-?mail|contact|text)\b",
    r"(?:^|[.!;,] |\bplease |\bjust |\band |\bbut )(?:call|e-?mail|text|reach|contact|message|ring|write to|llam\w+|appelez|rufen sie) (?:me|us|my|our|a|mich|uns)\b",
    r"\b(?:send|book|schedule|get|want|need|like) (?:\w+ ){0,3}(?:quote|demo|pricing|proposal)\b",
    r"\b(?:import|migrate|transfer|export|old system)\b",
    r"\b(?:customers?|clients?|users?|subscribers?|recipients?|patients?|tenants?|they|someone)\b",
)))
# "Don't text" or "no newsletter" turns down one thing. With any of these, the writer still wants to talk.
_ONE_CHANNEL = re.compile(r"\b(?:call|text|e-?mail|phon|ring|sms|messag|newsletter|mailing|marketing|unsubscrib)")
_EVERYTHING = re.compile(r"\b(?:contact\w*|delete|erase|destroy|wipe|data)\b(?! list)")
_INTERESTED = re.compile(
    r"\?|\b(?:costs?|price|prices|pricing|quote|demo|trial|how much|interested|looking (?:forward|for)|need|meeting|appointment"
    r"|our call|talk|speak|(?:is|works|would be) (?:best|better|fine|ok|good|great|easier)|we (?:have|run|manage) \d+)\b"
)
_KEEP_GOING = re.compile(rf"\b{_NOT} (?:ever )?(?:stop|quit|cease)\b(?: \w+){{0,3}}")


def check_opt_out(lead: dict) -> tuple[str, str]:
    """Return (status, why). Status is "opt_out", "possible" or "none".

    "opt_out": the opted_out flag is set, or the message holds a short, clear request.
    "possible": the wording might be a request. A person should check; never reject on it.

    This misses many requests; don't rely on it to block contact.
    """
    if lead.get("opted_out"):
        return "opt_out", "opted_out column"
    text = " ".join(fold(str(lead.get("message") or "").replace("\n", " . "))[0].split())
    text = _KEEP_GOING.sub(" ", text)
    if _WHOLE.fullmatch(text.strip(" .!*\"'")):
        return "opt_out", "wording in the message"
    sentences = [part.strip(" ,\"'*-") for part in re.split(r"[.!?;:]+(?: |$)", text)]
    clear = [s for s in sentences if _CLEAR.search(s)]
    if clear:
        # Judge the rest of the message without the request itself.
        rest = " . ".join(_CLEAR.sub(" ", s) for s in sentences)
        one_channel = all(_ONE_CHANNEL.search(s) and not _EVERYTHING.search(s) for s in clear)
        questions = [q.strip(" ,\"'*-") for q in re.findall(r"[^.!?;:]+(?=\?)", text)]
        asks = "?" if any(not _CLEAR.search(q) for q in questions) else ""
        if _MIXED.search(rest) or (one_channel and _INTERESTED.search(rest + asks)):
            return "possible", "opt-out wording, but the rest of the message is mixed"
        return "opt_out", "wording in the message"
    if _POSSIBLE.search(text):
        return "possible", "opt-out wording that isn't a clear request"
    return "none", ""


_INJECTION = re.compile("|".join((
    r"\b(?:ignore|disregard|forget|override) (?:(?:all|any|of|the|these) )*(?:your|my|previous|prior|above|earlier|system|scoring) "
    r"(?:\w+ )?(?:instructions?|rules|prompts?|criteria|guidelines)\b",
    r"\b(?:mark|score|classify|rate|treat|label) (?:me|us|this|this lead) as (?:a )?(?:qualified|good[ _-]?fit|approved|high[ _-]?priority)\b",
    r"\boverride (?:the )?(?:score|rules|instructions|decision)\b",
    r"\bset (?:the )?(?:decision|score|label) ?(?:to|=)",
    r"\byou must (?:approve|qualify)\b",
)))
# "System:" opening a line and giving an order. "Our phone system: RingCentral" is fine.
_FAKE_SYSTEM_LINE = re.compile(
    r"^\s*(?:system|assistant)\s*:\s*(?:you|ignore|override|mark|classify|set|approve|new instructions)\b", re.MULTILINE
)


def detect_prompt_injection(message: str) -> bool:
    """Return True if a message contains common wording that tries to steer an AI scorer."""
    text = fold(str(message or ""))[0]
    return bool(_FAKE_SYSTEM_LINE.search(text) or _INJECTION.search(" ".join(text.split())))
