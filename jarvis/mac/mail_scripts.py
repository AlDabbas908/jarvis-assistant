"""Fixed Mail.app scripts. Only argv carries names, mail, IDs and paths. JSON preserves field boundaries."""
_HEADER = '''
use framework "Foundation"
use scripting additions

on packed(rows)
    set dataBytes to current application's NSJSONSerialization's dataWithJSONObject:rows options:0 |error|:(missing value)
    return (current application's NSString's alloc()'s initWithData:dataBytes encoding:4) as text
end packed

on shortText(v, n)
    if v is missing value then return ""
    set t to v as text
    if (count t) > n then return (text 1 thru n of t) & "…"
    return t
end shortText

on folderFor(place)
    tell application "Mail"
        if place is "sent" then return sent mailbox
        if place is "drafts" then return drafts mailbox
        if place is "inbox" then return inbox
        error "Unknown mailbox"
    end tell
end folderFor
'''

ACCOUNTS = _HEADER + '''
on run argv
    if not (application "Mail" is running) then
        if (item 1 of argv) is "running" then return "null"
        tell application "Mail" to launch
    end if
    set rows to {}
    tell application "Mail"
        repeat with a in accounts
            if enabled of a then
                set aliasesList to email addresses of a
                if aliasesList is not missing value and aliasesList is not {} then
                    set end of rows to {id of a as text, name of a as text, aliasesList}
                end if
            end if
        end repeat
    end tell
    return my packed(rows)
end run
'''

# Mail can have six figures of messages. Never ask for 'every message whose ...'.
# Take a small range of object references, before asking for any of their properties.
PAGE = _HEADER + '''
on run argv
    set {place, offsetText, nText, ageText, modeKey, fromText, maxText} to argv
    set off to offsetText as integer
    set n to nText as integer
    set earliest to (current date) - (ageText as integer)
    set boxRef to my folderFor(place)
    set rows to {}
    set stamp to (current date)
    set incomplete to false
    tell application "Mail"
        if modeKey is "one" then
            set batchRefs to {message id off of boxRef}
            set moreRows to false
        else
            set total to count of messages of boxRef
            if total ≤ off then return my packed({{}, false, false})
            set newestFirst to true
            if total > 1 then set newestFirst to (date received of first message of boxRef) ≥ (date received of last message of boxRef)
            set hi to off + n
            if hi > total then set hi to total
            set lo to off + 1
            if not newestFirst then set {lo, hi} to {total - hi + 1, total - off}
            set batchRefs to get messages lo thru hi of boxRef
            if not newestFirst then set batchRefs to reverse of batchRefs
            set moreRows to total > off + n
        end if
        repeat with i from 1 to count of batchRefs
            set m to item i of batchRefs
            try
                set arrived to date received of m
                if arrived < earliest then
                    set moreRows to false
                    exit repeat
                end if
                set wantRow to true
                if modeKey is "unread" then set wantRow to not (read status of m)
                if wantRow then
                    if place is "inbox" then
                        set whoText to sender of m as text
                    else
                        set whoText to ""
                        if (count of to recipients of m) > 0 then
                            set rec to first to recipient of m
                            set whoText to (my shortText(name of rec, 256)) & " <" & (address of rec as text) & ">"
                        end if
                    end if
                    if fromText is "" or whoText contains fromText then
                        set accountKey to id of account of mailbox of m as text
                        set subj to my shortText(subject of m, 512)
                        set flagged to flagged status of m
                        set answered to was replied to of m
                        set end of rows to {accountKey, id of m as text, stamp - arrived, my shortText(whoText, 512), subj, not (read status of m), flagged, answered}
                        if (count rows) ≥ (maxText as integer) then exit repeat
                    end if
                end if
            on error
                set incomplete to true
            end try
        end repeat
    end tell
    return my packed({rows, moreRows, incomplete})
end run
'''

_ITEM = '''
on exactMessage(place, accountKey, messageKey)
    set boxRef to my folderFor(place)
    set uid to messageKey as integer
    tell application "Mail"
        set m to message id uid of boxRef
        if (id of m as text) is not messageKey or (id of account of mailbox of m as text) is not accountKey then error "Message changed"
        return m
    end tell
end exactMessage
'''

DETAIL = _HEADER + _ITEM + '''
on run argv
    set {place, accountKey, messageKey, modeKey} to argv
    set m to my exactMessage(place, accountKey, messageKey)
    set fileList to {}
    set incomplete to false
    set wordsText to ""
    tell application "Mail"
        if modeKey is not "files" then
            try
                set bodyText to content of m
                if bodyText is missing value then set incomplete to true
                set wordsText to my shortText(bodyText, 4000)
            on error
                set incomplete to true
            end try
        end if
        if modeKey is not "preview" then
            try
                set n to count of mail attachments of m
                if n > 20 then
                    set incomplete to true
                    set n to 20
                end if
                repeat with i from 1 to n
                    set f to mail attachment i of m
                    set end of fileList to {i, name of f as text, file size of f, downloaded of f}
                end repeat
            on error
                set incomplete to true
            end try
        end if
    end tell
    return my packed({wordsText, fileList, incomplete})
end run
'''

# For inbox review only, retrieve a few short previews per invocation, in request order.
PREVIEWS = _HEADER + _ITEM + '''
on run argv
    set snippets to {}
    repeat with i from 1 to (count argv) by 2
        set previewText to ""
        try
            set m to my exactMessage("inbox", item i of argv, item (i + 1) of argv)
            tell application "Mail" to set previewText to my shortText(content of m, 1500)
        end try
        set end of snippets to previewText
    end repeat
    return my packed(snippets)
end run
'''

SAVE = _HEADER + _ITEM + '''
on run argv
    set {place, accountKey, messageKey, ix, fileName, byteCount, dest} to argv
    set m to my exactMessage(place, accountKey, messageKey)
    set outputFile to POSIX file dest
    tell application "Mail"
        set f to mail attachment (ix as integer) of m
        considering case
            if (name of f as text) is not fileName or (file size of f as text) is not byteCount or not (downloaded of f) then error "File changed"
        end considering
        save f in outputFile
    end tell
    return "true"
end run
'''

# Same checks on the hidden outgoing message and on the copy Mail actually filed in Sent.
_CHECK = '''
on sameText(a, b)
    set lhs to current application's NSString's stringWithString:(a as text)
    return (lhs's isEqualToString:b) as boolean
end sameText

on matchesDraft(d, fromAddr, dests, subj, wordsText)
    tell application "Mail"
        if not (my sameText((extract address from (sender of d as text)), fromAddr)) then return false
        if not (my sameText(subject of d, subj)) then return false
        if (count of bcc recipients of d) > 0 or (count of cc recipients of d) > 0 then return false
        if (count of to recipients of d) is not (count dests) then return false
        repeat with i from 1 to count dests
            if not (my sameText((address of to recipient i of d as text), (item i of dests))) then return false
        end repeat
        if (class of d) is outgoing message then
            if (count of attachments of content of d) > 0 then return false
        else
            if (count of mail attachments of d) > 0 then return false
        end if
        set actual to content of d as text
    end tell
    set s to current application's NSString's stringWithString:actual
    set s to s's stringByReplacingOccurrencesOfString:(return & linefeed) withString:linefeed
    set s to s's stringByReplacingOccurrencesOfString:(return as text) withString:linefeed
    return (my sameText(s, wordsText)) or (my sameText(s, wordsText & linefeed))
end matchesDraft
'''

SEND = _HEADER + _ITEM + _CHECK + '''
on run argv
    set {accountKey, fromAddr, messageKey, subj, wordsText} to items 1 thru 5 of argv
    set dests to items 6 thru -1 of argv
    tell application "Mail"
        set foundAccounts to {}
        repeat with a in accounts
            if enabled of a and fromAddr is in (email addresses of a) then set end of foundAccounts to (id of a as text)
        end repeat
        if foundAccounts is not {accountKey} then return "false"
        if messageKey is "" then
            set d to make new outgoing message with properties {visible:false}
            repeat with dest in dests
                tell d to make new to recipient at end of to recipients with properties {address:(contents of dest)}
            end repeat
        else
            set original to my exactMessage("inbox", accountKey, messageKey)
            set d to reply original without opening window
        end if
        set sender of d to fromAddr
        set subject of d to subj
        set content of d to wordsText
        if not (my matchesDraft(d, fromAddr, dests, subj, wordsText)) then
            try
                delete d
            end try
            return "false"
        end if
        send d
    end tell
    return "true"
end run
'''

SENT = _HEADER + _CHECK + '''
on run argv
    set {accountKey, fromAddr, ageText, subj, wordsText} to items 1 thru 5 of argv
    set dests to items 6 thru -1 of argv
    set earliest to (current date) - (ageText as integer)
    set hits to {}
    tell application "Mail"
        set boxRef to sent mailbox
        set total to count of messages of boxRef
        if total is 0 then return "[]"
        set lo to 1
        set hi to total
        if total > 15 then
            if date sent of first message of boxRef ≥ date sent of last message of boxRef then
                set hi to 15
            else
                set lo to total - 14
            end if
        end if
        repeat with m in (get messages lo thru hi of boxRef)
            if ageText is "0" then
                set end of hits to (id of m as text)
            else if (date sent of m) ≥ earliest and (id of account of mailbox of m as text) is accountKey then
                if my matchesDraft(m, fromAddr, dests, subj, wordsText) then set end of hits to (id of m as text)
            end if
        end repeat
    end tell
    return my packed(hits)
end run
'''
