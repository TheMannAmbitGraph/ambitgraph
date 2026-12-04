/* Basename trap: a single-segment quoted include naming a file that
   only exists in a different directory of this fixture tree. A
   single-segment target resolves by position (pass i) only -- never
   by name -- so this stays unresolved and counted. */

#include "widget.h"

int use_widget(void) {
    return widget_make();
}
