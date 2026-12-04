package com.example;

public class Caller {
    void trigger() {
        Worker w = new Worker();
        w.process();
    }
}
