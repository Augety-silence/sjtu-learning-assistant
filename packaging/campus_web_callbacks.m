#import <Foundation/Foundation.h>

// WebKit提供的completion由Objective-C调用，保留Blocks ABI和arm64指针认证。
// Python只传入WebKit原始回调与固定类型的结果，不生成或执行网页脚本。
void sjtu_web_policy(void *raw, long value) {
    id callback = (__bridge id)raw;
    ((void (^)(NSInteger))callback)((NSInteger)value);
}
void sjtu_web_boolean(void *raw, bool value) {
    id callback = (__bridge id)raw;
    ((void (^)(BOOL))callback)(value);
}
void sjtu_web_object(void *raw, void *value) {
    id callback = (__bridge id)raw;
    ((void (^)(id))callback)((__bridge id)value);
}
void sjtu_web_done(void *raw) {
    id callback = (__bridge id)raw;
    ((void (^)(void))callback)();
}
