// A one-function Go package, the one service.go imports.
// This directory holds exactly ONE non-_test.go file, which is what
// makes the import from service.go resolve to an unambiguous file
// target under the single-file-package rule.
package store

// Get is the single exported function this package declares.
func Get() string {
	return "stored"
}
