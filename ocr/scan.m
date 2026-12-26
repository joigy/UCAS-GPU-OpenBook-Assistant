// 本地试卷识别。原始图片从 stdin 读取，不收文件路径，识别结果写到 stdout。
#import <Foundation/Foundation.h>
#import <CoreGraphics/CoreGraphics.h>
#import <ImageIO/ImageIO.h>
#import <Vision/Vision.h>

static void output(NSData *bytes) {
    [[NSFileHandle fileHandleWithStandardOutput] writeData:bytes];
}

static void json(id v) {
    NSData *data = [NSJSONSerialization dataWithJSONObject:v options:0 error:nil];
    if (data) output(data);
}

// 解码前限制像素数。ImageIO 缩略图会根据 EXIF 方向旋转并剥离定位元数据。
static CGImageRef decode(NSData *data) {
    if (!data.length || data.length > 32UL * 1024 * 1024) return NULL;
    CGImageSourceRef src = CGImageSourceCreateWithData((__bridge CFDataRef)data, NULL);
    if (!src) return NULL;
    CGImageRef image = NULL;
    if (CGImageSourceGetCount(src)>0) {
        NSDictionary *props=CFBridgingRelease(CGImageSourceCopyPropertiesAtIndex(src,0,NULL));
        int64_t w=[props[(__bridge NSString*)kCGImagePropertyPixelWidth] longLongValue];
        int64_t h=[props[(__bridge NSString*)kCGImagePropertyPixelHeight] longLongValue];
        if (w>=24 && h>=24 && w<=20000 && h<=20000 && w*h<=72000000) {
            NSDictionary *options=@{
                (__bridge NSString*)kCGImageSourceCreateThumbnailFromImageAlways:@YES,
                (__bridge NSString*)kCGImageSourceCreateThumbnailWithTransform:@YES,
                (__bridge NSString*)kCGImageSourceThumbnailMaxPixelSize:@(MIN(3840,MAX(w,h))),
                (__bridge NSString*)kCGImageSourceShouldCacheImmediately:@YES
            };
            image=CGImageSourceCreateThumbnailAtIndex(src,0,(__bridge CFDictionaryRef)options);
        }
    }
    CFRelease(src);
    return image;
}

static int preview(CGImageRef raw) {
    size_t w=CGImageGetWidth(raw), h=CGImageGetHeight(raw);
    CGColorSpaceRef rgb=CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
    CGContextRef ctx=CGBitmapContextCreate(NULL,w,h,8,0,rgb,kCGImageAlphaNoneSkipLast);
    CGColorSpaceRelease(rgb);
    if (!ctx) return 3;
    CGRect bounds=CGRectMake(0,0,w,h);
    CGContextSetRGBFillColor(ctx,1,1,1,1);
    CGContextFillRect(ctx,bounds);
    CGContextDrawImage(ctx,bounds,raw);
    CGImageRef image=CGBitmapContextCreateImage(ctx);
    CGContextRelease(ctx);
    if (!image) return 3;
    NSMutableData *result=[NSMutableData data];
    BOOL usePNG=w*h<1800000;
    CFStringRef uti=usePNG?CFSTR("public.png"):CFSTR("public.jpeg");
    CGImageDestinationRef out=CGImageDestinationCreateWithData((__bridge CFMutableDataRef)result,uti,1,NULL);
    BOOL ok=NO;
    if (out) {
        NSDictionary *p=@{(__bridge NSString*)kCGImageDestinationLossyCompressionQuality:@0.95};
        CGImageDestinationAddImage(out,image,(__bridge CFDictionaryRef)p);
        ok=CGImageDestinationFinalize(out);
        CFRelease(out);
    }
    CGImageRelease(image);
    if (ok) output(result);
    return ok?0:3;
}

static NSArray *recognize(CGImageRef image, NSString *mode) {
    VNRecognizeTextRequest *req=[VNRecognizeTextRequest new];
    req.recognitionLevel=VNRequestTextRecognitionLevelAccurate;
    BOOL latin=[mode hasPrefix:@"en"];
    req.recognitionLanguages=latin?@[@"en-US"]:@[@"zh-Hans",@"en-US"];
    req.usesLanguageCorrection=[mode hasSuffix:@"plus"];
    req.minimumTextHeight=0.0;
    if (req.usesLanguageCorrection) req.customWords=@[
        @"CUDA",@"SIMT",@"SIMD",@"SM",@"warp",@"GPU",@"Triton",@"blockDim",@"threadIdx",
        @"blockIdx",@"gridDim",@"cudaMemcpy",@"cudaMalloc",@"cudaFree",@"cudaDeviceSynchronize",
        @"cudaStreamSynchronize",@"OpenCL",@"OpenMP",@"cuDNN",@"cuBLAS",@"NVLink",@"SASS",
        @"coalescing",@"occupancy",@"PCIe",@"GDDR",@"TensorRT",@"FP32",@"TF32",@"BF16"
    ];
    NSError *error=nil;
    VNImageRequestHandler *handler=[[VNImageRequestHandler alloc] initWithCGImage:image options:@{}];
    if (![handler performRequests:@[req] error:&error]) {
        fprintf(stderr,"Vision error %ld\n",(long)error.code);
        return nil;
    }
    NSMutableArray *lines=[NSMutableArray array];
    for (VNRecognizedTextObservation *obs in req.results) {
        VNRecognizedText *best=[obs topCandidates:1].firstObject;
        if (!best.string.length) continue;
        CGRect b=obs.boundingBox;
        [lines addObject:@{@"text":best.string,@"confidence":@(best.confidence),
          @"box":@[@(b.origin.x),@(1-CGRectGetMaxY(b)),@(b.size.width),@(b.size.height)],
          @"tilt":@(atan2(obs.topLeft.y-obs.topRight.y,obs.topRight.x-obs.topLeft.x))}];
    }
    return lines;
}

int main(int argc, const char **argv) {
    @autoreleasepool {
        if (argc!=2) return 1;
        NSString *mode=@(argv[1]);
        if ([mode isEqualToString:@"languages"]) {
            VNRecognizeTextRequest *req=[VNRecognizeTextRequest new];
            json([req supportedRecognitionLanguagesAndReturnError:nil]);
            return 0;
        }
        NSData *data=[[NSFileHandle fileHandleWithStandardInput] readDataToEndOfFile];
        CGImageRef image=decode(data);
        if (!image) return 2;
        int status=0;
        if ([mode isEqualToString:@"preview"]) {
            status=preview(image);
        } else {
            NSMutableDictionary *result=[@{@"width":@(CGImageGetWidth(image)),@"height":@(CGImageGetHeight(image))} mutableCopy];
            for (NSString *pass in [mode componentsSeparatedByString:@","]) {
                @autoreleasepool {
                    NSArray *found=recognize(image,pass);
                    if (!found) { status=4; break; }
                    result[pass]=found;
                }
            }
            if (!status) json(result);
        }
        CGImageRelease(image);
        return status;
    }
}
