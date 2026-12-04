// An inline object arrow: a single-line object-literal arrow member is never
// read -- _JS_OBJ_PROP_ARROW is line-anchored (`(?m)^[ \t]*NAME[ \t]*:`),
// so a property that does not sit alone at the start of its own line
// (everything crammed onto one line, e.g. a call-site inline object
// literal) never matches. A limitation of the line anchor itself, which
// symbols.BLIND_SENTENCES discloses.
mount({ onClick: () => { doThing(); }, onHover: () => { doOtherThing(); } });

// control: the SAME properties, one per line, are read normally.
mount2({
  onClick: () => {
    doThing();
  },
  onHover: () => {
    doOtherThing();
  },
});
