package com.plain;

public class Starter {
    void boot() {
        Engine core = new Engine();
        Engine.ignite();
        core.spin();
    }
}
