package com.app;

import java.time.LocalDate;
import com.art.Article;

public class Diary {
    String stamp(Article note) {
        LocalDate today = LocalDate.now();
        String head = today.toString();
        String tail = LocalDate.now().plusDays(1).toString();
        return head + tail + note.toString();
    }
}
