// A Go main package that imports the store package beside it.
// Not a real service: each construct below is one shape of Go source
// that a reader of Go declarations and strings has to get right, so a
// check run over this file has something to find.
package main

import (
	"fmt"

	"example.test/golden/store"
)

// A parenthesized type group. gofmt indents these specs by one tab and
// the group uses PARENTHESES, so brace depth stays 0 while the column
// is 1 -- the construct a column-0-only tier misses entirely.
type (
	Widget struct {
		ID   int
		Name string
	}

	Reader interface {
		Read() string
	}
)

// A bracket separated by whitespace: an ARRAY type, not a generic.
type Buf [4]byte

// A bracket abutting the name: a type-parameter list.
type List[T any] struct {
	items []T
}

// Ungrouped package-level const and var -- the idiomatic single form.
const Version = "1.0"

var ErrMissing = fmt.Errorf("missing")

func (w *Widget) Label() string {
	return fmt.Sprintf("widget-%d", w.ID)
}

// A method on a GENERIC RECEIVER: the receiver's bracket precedes the
// method name, so a rule that stops the name at the first bracket on
// the line reads an empty or garbage name here.
func (l *List[T]) Len() int {
	return len(l.items)
}

// A raw string whose value ENDS IN A BACKSLASH. Go raw strings have no
// escape processing at all, so the backslash is an ordinary character
// and the very next backtick closes the literal. An escape-aware span
// consumes that backtick and runs to end of file.
func windowsPath() string {
	return `C:\dir\`
}

// This comment sits AFTER the raw string above and declares nothing.
// A reader that ran past the string's closing backtick would take
// this text for part of the string, and every declaration below it
// would go missing.

// A raw string containing what looks like a line comment.
func rawWithSlashes() string {
	return `not // a comment`
}

// A line comment mentioning a `backtick` in prose.
func braceRune() rune {
	b := '{'
	return b
}

// A rune literal whose VALUE is a backtick -- legal Go. A reader that
// looks for raw strings before runes opens a span here and hunts to the
// next backtick anywhere later in the file.
func tickRune() rune {
	return '`'
}

func main() {
	w := &Widget{ID: 1, Name: "one"}
	fmt.Println(w.Label(), store.Get(), Version, ErrMissing)
}
