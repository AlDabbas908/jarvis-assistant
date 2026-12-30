"""Fixed AppleScript for the running copy of Microsoft Excel.

Only operation names from this module select source. The arguments (including
cell matrices) are JSON on stdin. No shell, clipboard, files or Excel macros.
Ranges are read in bulk. Formula and formula R1C1 are Excel's invariant
properties. Excel translates to its local language for display.
"""

_COMMON = '''
use framework "Foundation"
use framework "ScriptingBridge"
use scripting additions

on encodeList(xs)
    set buf to current application's NSJSONSerialization's dataWithJSONObject:xs options:0 |error|:(missing value)
    if buf is missing value then error "Unsupported Excel value"
    return (current application's NSString's alloc()'s initWithData:buf encoding:4) as text
end encodeList

on blockOf(xs)
    -- Excel returns a scalar for one cell. Normalise dates and blanks locally,
    -- without asking Excel for any individual cells.
    if class of xs is not list then set xs to {{xs}}
    if (class of item 1 of xs) is not list then set xs to {xs}
    set epoch to current date
    set day of epoch to 1
    set year of epoch to 1899
    set month of epoch to December
    set day of epoch to 30
    set time of epoch to 0
    set buf to current application's NSMutableArray's array()
    repeat with lineRef in xs
        set rowData to contents of lineRef
        repeat with v in rowData
            if contents of v is missing value then
                set contents of v to ""
            else if class of contents of v is date then
                set contents of v to ((contents of v) - epoch) / days
            end if
        end repeat
        buf's addObject:rowData
    end repeat
    return buf as list
end blockOf

on addressAt(n, r)
    set letters_ to ""
    repeat while n > 0
        set n to n - 1
        set letters_ to (character id (65 + (n mod 26))) & letters_
        set n to n div 26
    end repeat
    return letters_ & (r as text)
end addressAt

-- Excel versions differ in which flags they expose. Query optional keys
-- through the running process so older dictionaries can compile the script.
on flagOf(obj, propName, fallback)
    if not (obj's respondsToSelector:propName) then return fallback
    set flag_ to obj's valueForKey:propName
    if flag_ is missing value then error "Missing flag"
    return flag_ as boolean
end flagOf

-- These properties have had different names in different Excel dictionaries.
-- Fail closed if the installed version has no way to check them.
on fieldOf(obj, keys_)
    repeat with key_ in keys_
        set k_ to contents of key_
        if (obj's respondsToSelector:k_) then return obj's valueForKey:k_
    end repeat
    error "Excel property unavailable"
end fieldOf

on run argv
    set packet to current application's NSFileHandle's fileHandleWithStandardInput()'s readDataToEndOfFile()
    set args_ to (current application's NSJSONSerialization's JSONObjectWithData:packet options:0 |error|:(missing value)) as list
    set verb to item 1 of argv
    if application "Microsoft Excel" is not running then return "closed"
    try
        tell application "Microsoft Excel"
            if not frontmost or (count of workbooks) is 0 then return "closed"
            set wb to active workbook
            set bookPath to full name of wb
            set activeName to name of active sheet
            if (count of selected sheets of active window) is not 1 then return "grouped"
            set bridge_ to current application's SBApplication's applicationWithBundleIdentifier:"com.microsoft.Excel"
            if not (my flagOf(bridge_, "ready", true)) then return "busy"
            set book_ to bridge_'s activeWorkbook()
            if my flagOf(book_, "date1904", false) then return "epoch"
            if (item 1 of args_) is not "" then
                considering case
                    if bookPath is not (item 1 of args_) or activeName is not (item 2 of args_) then return "changed"
                end considering
                if read only of wb then return "readonly"
                if my flagOf(book_, "autoSaveOn", false) then return "readonly"
            end if
'''
_END = '''
        end tell
    on error number errNo
        if errNo = -1743 then error "Not authorized to send Apple events to Microsoft Excel." number -1743
        return "busy"
    end try
end run
'''

_GUARD = '''
            if protect contents of ws or protect drawing objects of ws or protect scenarios of ws then return "protected"
            if (visible of ws) is false then return "hidden"
            set sheet_ to book_'s |worksheets|()'s objectWithName:(name of ws)
            set objects_ to my fieldOf(sheet_, {"listObjects", "tables"})
            set objCount to (objects_'s |count|()) as integer
'''

# Read a small overlap beyond CurrentRegion so a blank line before a total
# does not hide it. Python discards unrelated cells before any planning.
_READ = _COMMON + '''
            set allTabs to item 3 of args_
            set tabs_ to {active sheet}
            if allTabs then
                if (count of worksheets of wb) > 20 then return "many"
                set tabs_ to worksheets of wb
            end if
            set outputRows to {}
            repeat with tab_ in tabs_
                set ws to contents of tab_
''' + _GUARD + '''
                set used_ to used range of ws
                if allTabs then
                    set rg to used_
                else
                    set rg to current region of active cell
                end if
                set firstR to first row index of rg
                set firstC to first column index of rg
                set nRows to count of rows of rg
                set nCols to count of columns of rg
                if nCols > 100 or nRows * nCols > 500000 then return "large"
                if (merge cells of rg) is not false then return "merged"
                set tableName to ""
                set totalsAt to 0
                repeat with k from 1 to objCount
                    set tabObj to objects_'s objectAtIndex:(k - 1)
                    set tabRange to my fieldOf(tabObj, {"rangeObject", "listObjectRange", "tableRange", "range"})
                    if (tabRange's firstRowIndex() as integer) = firstR and (tabRange's firstColumnIndex() as integer) = firstC and (tabRange's |rows|()'s |count|() as integer) = nRows and (tabRange's |columns|()'s |count|() as integer) = nCols then
                        if not (my fieldOf(tabObj, {"showHeaders"}) as boolean) then return "merged"
                        set tableName to tabObj's |name|() as text
                        if (my fieldOf(tabObj, {"showTotals"}) as boolean) then set totalsAt to firstR + nRows - 1
                    end if
                end repeat
                set beginR to firstR
                set lastR to firstR + nRows - 1
                if not allTabs and tableName = "" then
                    set usedEnd to (first row index of used_) + (count of rows of used_) - 1
                    if firstR - 2 ≥ (first row index of used_) then set beginR to firstR - 2
                    if usedEnd ≥ lastR + 2 then
                        if usedEnd > lastR + 33 then set usedEnd to lastR + 33
                        set lastR to usedEnd
                    end if
                    set rg to range ((my addressAt(firstC, beginR)) & ":" & (my addressAt(firstC + nCols - 1, lastR))) of ws
                end if
                set vals to my blockOf(value of rg)
                set forms to my blockOf(formula of rg)
                set end of outputRows to {(name of ws), firstR, firstC, nRows, beginR, vals, forms, tableName, totalsAt, objCount}
            end repeat
            return my encodeList({bookPath, activeName, outputRows})
''' + _END

# A second bridge call can follow a confirmation or another sheet's edit.
# Recheck identity, protection and the exact target *inside* the writing call.
_TARGET = _COMMON + '''
            set ws to worksheet (item 3 of args_) of wb
''' + _GUARD + '''
            if (count of pivot tables of ws) > 0 then return "pivot"
            set rg to range (item 4 of args_) of ws
            if (item 7 of args_) is "" and objCount > 0 then return "changed"
            if (item 7 of args_) is not "" and objCount = 0 then return "changed"
            if (merge cells of rg) is not false then return "merged"
            set arg_ to item 5 of args_
            set expected_ to item 6 of args_
            set undoing to (verb = "restore")
            if verb = "verify" then
                calculate
                return my encodeList({my blockOf(value of rg), my blockOf(formula of rg)})
            end if
'''

_MOVING = '''
            if (hidden of entire row of rg) is not false then return "hidden"
            if my flagOf(sheet_, "filterMode", false) then return "filtered"
            if (item 7 of args_) is "" and (my fieldOf(sheet_, {"autoFilterMode", "autofilterMode"}) as boolean) then return "filtered"
            if (has formula of rg) is not false or (count of hyperlinks of rg) > 0 then return "formulas"
'''
_COLOURS = '''
            if (count of comments of ws) > 0 then return "comments"
            if (sheet_'s respondsToSelector:"commentsThreaded") then
                if (sheet_'s commentsThreaded()'s |count|() as integer) > 0 then return "comments"
            end if
            set fillIndex to color index of interior object of rg
            set inkIndex to color index of font object of rg
            if fillIndex is missing value or inkIndex is missing value then return "colours"
            if (fillIndex as text) is not in {"-4142", "color index none", "none"} then return "colours"
            if (inkIndex as text) is not in {"-4105", "color index automatic", "automatic"} then return "colours"
'''

# Even format-only changes check the current style. Their undo deliberately
# never writes values, so typing into a newly bold heading is safe.
_CELLS = '            set snap to {my blockOf(value of rg), my blockOf(formula of rg)}\n'
_NUMBER = '''
            set fmt to number format of rg
            if fmt is missing value or fmt is "" then return "mixed"
'''
_FILTER = '''
            set snap to {}
            if (my fieldOf(sheet_, {"autoFilterMode", "autofilterMode"}) as boolean) then
                set f to my fieldOf(sheet_, {"autoFilter", "autofilter"})
                set filterRange to my fieldOf(f, {"rangeObject", "range"})
                set snap to {filterRange's firstRowIndex() as integer, filterRange's firstColumnIndex() as integer, filterRange's |rows|()'s |count|() as integer, filterRange's |columns|()'s |count|() as integer}
                set rules_ to f's |filters|()
                repeat with j from 1 to (rules_'s |count|() as integer)
                    set rule_ to rules_'s objectAtIndex:(j - 1)
                    if (my fieldOf(rule_, {"on", "onProperty", "enabled"}) as boolean) then
                        set crit_ to my fieldOf(rule_, {"criteria1", "criterion1"})
                        set end of snap to {j, crit_ as text, rule_'s |operator|() as text}
                    end if
                end repeat
            end if
'''
_CHART = '''
            set snap to {}
            repeat with ch in chart objects of ws
                set end of snap to {name of ch, (chart type of chart of ch) as text, left position of ch, top of ch, width of ch, height of ch}
            end repeat
'''

_STATES = {
    "sort": _MOVING + _COLOURS + _CELLS,
    "duplicates": _MOVING + _COLOURS + _CELLS,
    "dates": _MOVING + _NUMBER + _CELLS + '            set end of snap to fmt\n',
    "format": _NUMBER + '            set snap to {fmt}\n',
    "bold": '''
            set wasBold to bold of font object of rg
            if wasBold is missing value then return "mixed"
            set snap to {wasBold}
''',
    "column": _CELLS,
    "total": _CELLS,
    "filter": _FILTER,
    "chart": _CHART,
}

_WRITES = {
    "sort": "set value of rg to arg_",
    "duplicates": "set value of rg to arg_",
    "dates": "set number format of rg to item 2 of arg_\nset value of rg to item 1 of arg_",
    "format": "set number format of rg to arg_",
    "bold": "set bold of font object of rg to arg_",
    "column": '''
        if undoing then
            clear contents rg
        else
            set headerCell to range (item 1 of arg_) of ws
            set bodyCells to range (item 2 of arg_) of ws
            set value of headerCell to item 3 of arg_
            set formula r1c1 of bodyCells to item 4 of arg_
        end if
''',
    "total": '''
        if undoing then
            clear contents rg
        else
            set formula r1c1 of rg to arg_
        end if
''',
    "filter": '''
        if undoing then
            autofilter range rg
        else
            autofilter range rg field (item 1 of arg_) criteria1 (item 2 of arg_)
        end if
''',
    "chart": '''
        if undoing then
            delete chart object (item 1 of arg_) of ws
        else
            set obj_ to make new chart object at end of chart objects of ws
            set name of obj_ to item 1 of arg_
            set left position of obj_ to (left position of rg) + (width of rg) + 15
            set top of obj_ to top of rg
            set theChart to chart of obj_
            set source data theChart source rg
            set chart type of theChart to item 2 of arg_
        end if
''',
}


def script(op):
    if op == "read":
        return _READ
    if op == "verify":
        return _TARGET + _END
    return _TARGET + _STATES[op] + '''
            if verb = "inspect" then return my encodeList(snap)
            if (item 2 of argv) = "filter" and not undoing and (hidden of entire row of rg) is not false then return "hidden"
            set seen_ to current application's NSArray's arrayWithArray:snap
            if not (seen_'s isEqualToArray:expected_) then return "changed"
            considering case
                if (full name of active workbook) is not bookPath or (name of active sheet) is not activeName then return "changed"
            end considering
            set outcome_ to "done"
            set oldEvents to enable events
            set enable events to false
            try
''' + _WRITES[op] + '''
            on error
                set outcome_ to "partial"
            end try
            set enable events to oldEvents
            -- Return the resulting state in this call. Never adopt a later
            -- edit during another process launch as Jarvis's own work.
            try
''' + _STATES[op] + '''
                return my encodeList({outcome_, snap})
            on error
                return "unknown"
            end try
''' + _END
