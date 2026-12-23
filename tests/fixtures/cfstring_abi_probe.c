/* Copyright 2026 Computer Use Agent contributors */
/* Developer-only SDK ABI probe. No AX, AppKit, window or user-data access. */
#include <CoreFoundation/CFString.h>
#include <stddef.h>
#include <stdio.h>

int main(void) {
    CFTypeID (*get_type)(CFTypeRef) = CFGetTypeID;
    CFTypeID (*string_type)(void) = CFStringGetTypeID;
    CFIndex (*length)(CFStringRef) = CFStringGetLength;
    void (*characters)(CFStringRef, CFRange, UniChar *) = CFStringGetCharacters;
    CFStringRef (*copy)(CFAllocatorRef, CFStringRef) = CFStringCreateCopy;
    CFStringRef (*create)(CFAllocatorRef, const UniChar *, CFIndex) =
        CFStringCreateWithCharacters;
    void (*release)(CFTypeRef) = CFRelease;
    (void)get_type; (void)string_type; (void)length; (void)characters;
    (void)copy; (void)create; (void)release;
    printf("{\"index\":%zu,\"type_id\":%zu,\"unit\":%zu,\"pointer\":%zu,"
           "\"range\":%zu,\"range_align\":%zu,\"location\":%zu,\"length\":%zu,"
           "\"signed_index\":%d,\"unsigned_type\":%d,\"unsigned_unit\":%d}\n",
           sizeof(CFIndex), sizeof(CFTypeID), sizeof(UniChar), sizeof(CFStringRef),
           sizeof(CFRange), _Alignof(CFRange), offsetof(CFRange, location),
           offsetof(CFRange, length), ((CFIndex)-1 < 0), ((CFTypeID)-1 > 0),
           ((UniChar)-1 > 0));
    return 0;
}
