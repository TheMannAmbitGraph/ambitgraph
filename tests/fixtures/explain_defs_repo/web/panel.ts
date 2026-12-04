export function plainPanel(value: string): string {
  return value;
}

// Shows the gauge panel.
@Component({
  selector: "gauge-panel",
})
export class GaugePanel {
  // Sets the panel title.
  @Input() set title(value: string) { this.name = value; }
  plainMember(): void {
  }
}
