import { expect, it } from "vitest";
import { academicGalleryScenes } from "@/ui/product/academicGalleryScenes";

it("教学ICS场景复用生产App，有操作前入口、真实点击与操作后数量反馈", () => {
  const scene = academicGalleryScenes.find(
    (entry) => entry.id === "product-timetable-import",
  )!;
  expect(scene.path).toBe("tests/fixtures/product-page.html");
  expect(scene.view).toBe("calendar");
  expect(scene.steps.map((step) => step.kind)).toEqual([
    "observe",
    "click",
    "observe",
    "observe",
  ]);
  expect(scene.steps[1]).toMatchObject({ text: "导入 ICS", exact: true });
  expect(scene.steps[2].text).toContain("2 门课程、2 节课");
  expect(scene.steps[3].text).toContain("合成");
});
