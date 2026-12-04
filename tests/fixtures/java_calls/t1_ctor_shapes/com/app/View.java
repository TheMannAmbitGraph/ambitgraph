package com.app;

import com.ui.Widget;
import com.ui.Face;

public class View {
    void draw() {
        Widget one = new Widget<>(2);
        Widget two = new Widget<String>(2);
        Face cover = new Face() {
            public void run() {
            }
        };
    }
}
