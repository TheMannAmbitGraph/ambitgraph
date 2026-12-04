package com.app;

import static com.lib.MathUtil.clamp;

public class Calc {
    int wrap(int x) {
        return clamp(x);
    }
}
