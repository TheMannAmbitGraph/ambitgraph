import java.util.List;

/** Renders the site banner block. The text block below is the whole
 *  point of this fixture: its body carries comment markers that are
 *  STRING CONTENT, the construct the triple-quote capability exists
 *  to keep out of the comment scan. */
public class Banner {

    private static final String TEMPLATE = """
        <!-- banner -->
        // this is template text, not a Java comment
        /* neither is this */
        <div class="banner">%s</div>
        """;

    private static final String MARK = "v1 // marker is string text";

    private final List<String> lines;

    public Banner(List<String> lines) {
        this.lines = lines;
    }

    public String render(String title) {
        return TEMPLATE.formatted(title);
    }

    public int lineCount() {
        return lines.size(); // a real comment, after real code
    }
}
