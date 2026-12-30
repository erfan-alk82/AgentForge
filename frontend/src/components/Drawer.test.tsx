import { render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Drawer } from "./Drawer";

const proto = HTMLDialogElement.prototype;
const native = { showModal: proto.showModal, close: proto.close };

afterEach(() => Object.assign(proto, native));

describe("Drawer", () => {
  it("closes its dialog while still in the page when it is removed, so focus goes back", () => {
    const wasInPage: boolean[] = [];
    proto.showModal = vi.fn(function (this: HTMLDialogElement) {
      this.setAttribute("open", "");
    });
    proto.close = vi.fn(function (this: HTMLDialogElement) {
      wasInPage.push(this.isConnected);
      this.removeAttribute("open");
    });
    const { unmount } = render(
      <Drawer isOpen title="Panel" onClose={vi.fn()}>
        Text
      </Drawer>,
    );

    unmount();

    expect(wasInPage).toEqual([true]);
  });
});
