// Synthetic header. Declares a namespaced class with one inline member and
// one free function, and wraps a C-compatible declaration in a linkage block.
#ifndef WIDGET_H
#define WIDGET_H

#ifdef __cplusplus
extern "C" {
#endif

int widget_version(void);

#ifdef __cplusplus
}
#endif

// A plain definition both grammars read identically.
static int widget_default_width(void) { return 16; }

namespace shapes {

class Widget {
 public:
  Widget() = default;
  ~Widget() = delete;

  // Defined inside the class body: owned by shapes::Widget.
  int width() const { return width_; }

  void resize(int width);
  int area() const;
  int perimeter() const;

 private:
  int width_ = 0;
  int height_ = 0;
};

int clamp_width(int width);

}  // namespace shapes

#endif  // WIDGET_H
