// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import {
  galleryTargetBox,
  watchGalleryClicks,
} from "@/ui/product/galleryClickEffects";

afterEach(() => {
  document.body.replaceChildren();
  vi.restoreAllMocks();
});
it("嵌套控件坐标包含父iframe偏移", () => {
  const root = document.createElement("iframe");
  document.body.append(root);
  const nested = root.contentDocument!.createElement("iframe");
  root.contentDocument!.body.append(nested);
  const button = nested.contentDocument!.createElement("button");
  nested.contentDocument!.body.append(button);
  vi.spyOn(button, "getBoundingClientRect").mockReturnValue({
    x: 10,
    y: 20,
    width: 30,
    height: 40,
  } as DOMRect);
  vi.spyOn(nested, "getBoundingClientRect").mockReturnValue({
    x: 100,
    y: 200,
    width: 400,
    height: 500,
  } as DOMRect);
  expect(galleryTargetBox(button, root)).toEqual({
    x: 110,
    y: 220,
    w: 30,
    h: 40,
  });
});
it("手动点击特效可触发且卸载后不遗留监听", () => {
  const root = document.createElement("iframe");
  document.body.append(root);
  const button = root.contentDocument!.createElement("button");
  button.textContent = "展开正文";
  root.contentDocument!.body.append(button);
  const onClick = vi.fn();
  const stop = watchGalleryClicks(root, onClick);
  button.click();
  expect(onClick).toHaveBeenCalledTimes(1);
  expect(onClick.mock.calls[0][1]).toBe("展开正文");
  stop();
  button.click();
  expect(onClick).toHaveBeenCalledTimes(1);
});

it("新阅读窗口通知宿主定位，正文输入不重复定位，卸载后无晚到回调", async () => {
  const root = document.createElement("iframe");
  document.body.append(root);
  const doc = root.contentDocument!;
  const onDialog = vi.fn();
  const stop = watchGalleryClicks(root, vi.fn(), onDialog);
  const dialog = doc.createElement("section");
  dialog.setAttribute("role", "dialog");
  vi.spyOn(dialog, "getBoundingClientRect").mockReturnValue({
    width: 300,
    height: 500,
  } as DOMRect);
  doc.body.append(dialog);
  await new Promise((resolve) => setTimeout(resolve, 0));
  expect(onDialog).toHaveBeenCalledOnce();
  dialog.textContent = "搜索关键词后显示新正文";
  await new Promise((resolve) => setTimeout(resolve, 0));
  expect(onDialog).toHaveBeenCalledOnce();
  stop();
  const late = doc.createElement("section");
  late.setAttribute("role", "dialog");
  vi.spyOn(late, "getBoundingClientRect").mockReturnValue({
    width: 300,
    height: 500,
  } as DOMRect);
  doc.body.append(late);
  await new Promise((resolve) => setTimeout(resolve, 0));
  expect(onDialog).toHaveBeenCalledOnce();
});
