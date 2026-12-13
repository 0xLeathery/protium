#import <Metal/Metal.h>
#include <time.h>
int main(int argc,char**argv){@autoreleasepool{
 id<MTLDevice> d=MTLCreateSystemDefaultDevice();
 for(int i=1;i<argc;i++){
  NSString*src=[NSString stringWithContentsOfFile:@(argv[i]) encoding:NSUTF8StringEncoding error:nil];
  MTLCompileOptions*o=[MTLCompileOptions new]; o.mathMode=MTLMathModeFast; o.mathFloatingPointFunctions=MTLMathFloatingPointFunctionsFast;
  o.languageVersion=(MTLLanguageVersion)0x40001; src=[src stringByAppendingFormat:@"\n// nonce %d %ld\n",i,(long)time(NULL)];
  struct timespec a,b; clock_gettime(CLOCK_MONOTONIC,&a);
  NSError*e=nil; id<MTLLibrary> l=[d newLibraryWithSource:src options:o error:&e];
  clock_gettime(CLOCK_MONOTONIC,&b);
  double ms=(b.tv_sec-a.tv_sec)*1e3+(b.tv_nsec-a.tv_nsec)/1e6;
  printf("%s %.0f ms %s\n",argv[i],ms,l?"ok":[[e localizedDescription] UTF8String]);
 }}}
