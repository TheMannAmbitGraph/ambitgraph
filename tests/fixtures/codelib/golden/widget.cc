// Synthetic implementation. Defines the header's members out of line and one
// free function that another function in this file calls.
#include "widget.h"

namespace shapes {

int clamp_width(int width) {
  if (width < 1) {
    return 1;
  }
  return width;
}

void Widget::resize(int width) {
  width_ = clamp_width(width);
}

int Widget::area() const {
  return width_ * height_;
}

}  // namespace shapes

// Defined at file scope with a fully qualified name: the column-0 shape the
// C grammar also reads, under the unqualified name alone.
int shapes::Widget::perimeter() const {
  return 2 * (width_ + height_);
}

extern "C" int widget_version(void) { return 1; }
