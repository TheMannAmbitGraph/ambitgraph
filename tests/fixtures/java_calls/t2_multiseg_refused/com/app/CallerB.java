package com.app;

import com.out.Bar;

public class CallerB {
    void poke() {
        Outer.Bar.thing();
    }
}
